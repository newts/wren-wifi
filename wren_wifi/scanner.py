"""Finding interfaces and running scans in the background.

Two ways to scan:
  standard  NetworkManager is asked to rescan and the kernel's results are
            read with `iw scan dump`. Needs no root.
  admin     `iw scan` through a small root helper started with pkexec (or
            directly when already root). Faster, and the only way to scan
            chosen channels, so Hunt mode always uses it.
"""

import os
import shlex
import shutil
import subprocess
import threading
import time

from .iwparse import parse

NET = "/sys/class/net"
_ENV = dict(os.environ, LC_ALL="C.UTF-8",
            PATH=os.environ.get("PATH", "") + ":/usr/sbin:/sbin")


class ScanError(Exception):
    pass


class Busy(Exception):
    """The radio is in use; worth trying again shortly."""


def interfaces():
    try:
        return sorted(n for n in os.listdir(NET)
                      if os.path.exists(f"{NET}/{n}/phy80211"))
    except OSError:
        return []


def helper_path():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(here, "libexec", "wren-wifi-helper")
    if os.path.exists(path):
        return path
    raise ScanError("The scan helper is missing. Reinstall Wren WiFi.")


def _run(*command, timeout=30):
    try:
        done = subprocess.run(command, stdin=subprocess.DEVNULL, env=_ENV,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              timeout=timeout)
    except FileNotFoundError:
        raise ScanError(f"The '{command[0]}' program is not installed.") from None
    except subprocess.TimeoutExpired:
        raise ScanError(f"'{command[0]}' did not answer.") from None
    return done.returncode, done.stdout.decode("utf-8", "replace")


def check(code, output):
    """Turn iw's result into networks or a readable error."""
    if code == 0:
        return parse(output)
    text = " ".join(output.split())
    if "(-16)" in text or "(-11)" in text:
        raise Busy(text)
    if "(-100)" in text:
        raise ScanError("The interface is down, or WiFi is switched off.")
    if "(-19)" in text or "no such interface" in text:
        raise ScanError("The interface is gone.")
    if "(-22)" in text:
        raise ScanError("This adapter cannot scan those channels.")
    raise ScanError(text or f"The scan failed (code {code}).")


class Helper:
    """Keeps one root helper running so the password is asked only once."""

    def __init__(self):
        self.process = None
        self.ready = False
        self.refusals = 0
        # Held for a whole request and answer, and while asking permission.
        self.lock = threading.Lock()

    def _start(self):
        elevate = shlex.split(os.environ.get("WREN_ELEVATE", "pkexec"))
        if os.geteuid() == 0:
            elevate = []
        elif not elevate or not shutil.which(elevate[0], path=_ENV["PATH"]):
            raise ScanError("Administrator scanning needs 'pkexec' (polkit).")
        process = self.process = subprocess.Popen(
            elevate + [helper_path()], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        if process.stdout.readline() != b"READY\n":
            self.refusals += 1
            self.close()
            raise ScanError("Administrator permission was not given.")
        self.ready = True

    def request(self, interface, freqs, stop):
        """Networks, or None when stopped first. Workers queue here, so
        pressing buttons during the password prompt does not open another."""
        refusals = self.refusals
        with self.lock:
            if stop.is_set():
                return None
            if refusals != self.refusals:
                raise ScanError("Administrator permission was not given.")
            if self.process is None:
                self._start()
            if stop.is_set():
                return None
            return self.scan(interface, freqs)

    def scan(self, interface, freqs):
        if self.process is None:
            self._start()
        process = self.process
        try:
            words = ["scan", interface] + [str(f) for f in freqs]
            process.stdin.write((" ".join(words) + "\n").encode())
            process.stdin.flush()
            code, size = process.stdout.readline().split()
            data = process.stdout.read(int(size))
        except (OSError, ValueError):
            self.close()
            raise ScanError("The scan helper stopped.") from None
        return check(int(code), data.decode("utf-8", "replace"))

    def close(self):
        """Closing its stdin is what tells the helper to exit."""
        process, self.process, self.ready = self.process, None, False
        if process:
            try:
                process.stdin.close()
            except OSError:
                pass
            threading.Thread(target=process.wait, daemon=True).start()


class Scanner:
    """Runs scans until stopped. Callbacks are called on the worker thread."""

    PAUSE = 0.5

    def __init__(self, on_result, on_error):
        self.on_result = on_result      # (token, networks)
        self.on_error = on_error        # (token, message)
        self.token = 0
        self.helper = Helper()
        self._stop = None

    @property
    def running(self):
        return self._stop is not None

    def start(self, interface, freqs=(), admin=False, period=None):
        """period: aim for one scan every so many seconds, instead of
        resting PAUSE seconds after each."""
        # Once permission is there, use it for everything: NetworkManager can
        # keep serving old results for a while after somebody else's scans.
        admin = (admin or bool(freqs) or os.geteuid() == 0
                 or self.helper.ready)
        self.stop(keep_prompt=admin)
        self.token += 1
        self._stop = threading.Event()
        threading.Thread(
            target=self._work, daemon=True,
            args=(self.token, self._stop, self.helper, interface,
                  list(freqs), admin, period)).start()

    def stop(self, keep_prompt=False):
        if self._stop:
            self._stop.set()
            self._stop = None
            # Nobody needs the answer to an open password prompt any more.
            if (self.helper.process and not self.helper.ready
                    and not keep_prompt):
                self.helper.close()
                self.helper = Helper()

    def close(self):
        self.stop()
        self.helper.close()

    def _work(self, token, stop, helper, interface, freqs, admin, period):
        busy = 0
        while not stop.is_set():
            began = time.monotonic()
            try:
                if admin:
                    found = helper.request(interface, freqs, stop)
                else:
                    found = self._standard(interface, stop)
                busy = 0
                if not stop.is_set():
                    self.on_result(token, found)
            except Busy:
                if not busy:
                    busy_since = began
                busy += 1
                if began - busy_since > 10 and not stop.is_set():
                    self.on_error(token, "The WiFi adapter stays busy.")
                    return
            except ScanError as error:
                if not stop.is_set():
                    self.on_error(token, str(error))
                return
            except Exception as error:      # never die silently
                if not stop.is_set():
                    self.on_error(token, f"Unexpected problem: {error!r}")
                return
            if period is None:
                stop.wait(self.PAUSE)
            else:       # always leave the radio a little time for traffic
                stop.wait(max(0.02, period - (time.monotonic() - began)))

    @staticmethod
    def _standard(interface, stop):
        code, text = _run("nmcli", "device", "wifi", "rescan",
                          "ifname", interface)
        # "not allowed" just means that a scan is already on its way.
        if code and "not allowed" not in text:
            raise ScanError(
                "NetworkManager could not scan this interface. Try "
                "Scan > Administrator scanning.\n\n" + text.strip())
        # Results arrive after a few seconds; stop waiting once they do.
        end = time.monotonic() + 8
        while True:
            if stop.wait(1):
                return []
            found = check(*_run("iw", "dev", interface, "scan", "dump"))
            fresh = [n for n in found if not n.associated
                     and (n.last_seen.timestamp() > time.time() - 2.5)]
            if fresh or time.monotonic() > end:
                return found
