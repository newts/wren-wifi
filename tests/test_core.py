import datetime
import os
import subprocess
import tempfile
import threading
import unittest

from wren_wifi import channels, files, iwparse, oui, scanner, themes
from wren_wifi.model import Network, NetworkList

HERE = os.path.dirname(os.path.abspath(__file__))
HELPER = os.path.join(HERE, "..", "libexec", "wren-wifi-helper")
NOW = datetime.datetime(2026, 1, 2, 3, 4, 5)


def sample():
    with open(os.path.join(HERE, "sample_scan.txt"), encoding="utf-8") as f:
        return iwparse.parse(f.read(), NOW)


class Parser(unittest.TestCase):
    def setUp(self):
        self.nets = sample()

    def test_incomplete_block_dropped(self):
        self.assertEqual(len(self.nets), 5)

    def test_ssid(self):
        self.assertEqual(self.nets[0].ssid, "Café \\ Bar")
        self.assertEqual(self.nets[1].ssid, "")
        self.assertEqual(iwparse.decode_ssid(r"\xff\xfe"), r"\xff\xfe")
        self.assertEqual(iwparse.decode_ssid("Кафе"), "Кафе")

    def test_security(self):
        self.assertEqual([n.security for n in self.nets],
                         ["WPA2/WPA3", "WPA/WPA2 PSK", "WPA2 Enterprise",
                          "Open", "WEP"])
        self.assertEqual(self.nets[1].cipher, "TKIP/CCMP")

    def test_width_and_center(self):
        # HT20/HT40 is only an ability; the first network runs at 20 MHz.
        self.assertEqual([(n.width, n.center) for n in self.nets],
                         [(20, 2447), (40, 2422), (80, 5610), (160, 5250),
                          (20, 2437)])
        self.assertEqual(self.nets[1].channel_text, "1+5")

    def test_details(self):
        net = self.nets[0]
        self.assertTrue(net.associated)
        self.assertEqual((net.stations, net.utilization), (5, 20.0))
        self.assertEqual(NOW - net.last_seen, datetime.timedelta(seconds=1.5))


class Channels(unittest.TestCase):
    def test_round_trip(self):
        for band, known in (("2.4", channels.CHANNELS_24),
                            ("5", channels.CHANNELS_5),
                            ("6", channels.CHANNELS_6)):
            for channel in known:
                freq = channels.to_freq(channel, band)
                self.assertEqual(channels.to_channel(freq), channel)
                self.assertEqual(channels.band_of(freq), band)

    def test_hunt_list(self):
        self.assertEqual(channels.parse_hunt_list("1, 6,1, 36-44 ,5745,6g5"),
                         [2412, 2437, 5180, 5200, 5220, 5745, 5975])
        for bad in ("", "x", "99", "1,-", "6-1"):
            with self.assertRaises(ValueError):
                channels.parse_hunt_list(bad)


class Merging(unittest.TestCase):
    def net(self, seconds, signal, ssid="a"):
        when = NOW + datetime.timedelta(seconds=seconds)
        return Network("m", ssid, frequency=2412, signal=signal,
                       first_seen=when, last_seen=when).finish()

    def test_merge(self):
        known = NetworkList()
        known.merge([self.net(0, -50)])
        self.assertEqual(known.merge([self.net(0, -40)]), [])
        known.merge([self.net(9, -70, "")])
        net = known.items["m"]
        self.assertEqual((net.signal, net.strongest, net.ssid, net.first_seen),
                         (-70, -50, "a", NOW))

    def test_expired(self):
        known = NetworkList()
        known.merge([self.net(0, -50)])
        age = datetime.timedelta(minutes=3)
        self.assertEqual(known.expired(age, NOW + age), [])
        self.assertEqual(
            known.expired(age, NOW + age + datetime.timedelta(seconds=1)), ["m"])


class Files(unittest.TestCase):
    def test_round_trips(self):
        nets = sample()
        nets[0].ssid = 'comma, "quote"'
        with tempfile.TemporaryDirectory() as folder:
            for kind in ("csv", "json"):
                path = os.path.join(folder, "x." + kind)
                getattr(files, "export_" + kind)(path, nets)
                back = files.import_any(path)
                for a, b in zip(nets, back):
                    for name in ("bssid", "ssid", "security", "cipher", "width",
                                 "channel", "frequency", "center", "signal",
                                 "stations", "utilization"):
                        self.assertEqual(getattr(a, name), getattr(b, name),
                                         (kind, name))
                self.assertEqual(len(nets), len(back))
                with open(path, "w", encoding="utf-8") as f:
                    f.write("nonsense")
                with self.assertRaises(files.FileError):
                    files.import_any(path)

    def test_sparrow_csv(self):
        row = ('AA:BB:CC:00:00:01,Acme,"<Unknown (13)>",PSK,CCMP,1+5,2412,-60,'
               '-55,40,01/02/2026 03:04:05,01/02/2026 03:00:00,'
               + ",".join(["False,0.0,0.0,0.0,0.0"] * 2) + ",12.5,3\n")
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "s.csv")
            with open(path, "w", encoding="utf-8") as f:
                f.write(",".join(files.HEADER) + "\n" + row)
            net = files.import_any(path)[0]
        self.assertEqual((net.ssid, net.center, net.stations, net.last_seen),
                         ("", 2422, 3, NOW))


class Helper(unittest.TestCase):
    def test_rejects_bad_requests(self):
        requests = ("rm -rf\n", "scan nosuch0\n", "scan ../lo\n",
                    "scan lo 2412;id\n", "scan --help\n", "\n")
        done = subprocess.run([HELPER], input="".join(requests).encode(),
                              stdout=subprocess.PIPE, timeout=10, check=True)
        lines = done.stdout
        self.assertTrue(lines.startswith(b"READY\n"))
        self.assertEqual(lines.count(b"bad request"), 2)
        self.assertEqual(lines.count(b"no such interface"), 3)
        self.assertEqual(lines.count(b"bad frequency"), 1)

    def test_errors(self):
        with self.assertRaises(scanner.Busy):
            scanner.check(240, "command failed: Device or resource busy (-16)")
        with self.assertRaisesRegex(scanner.ScanError, "down"):
            scanner.check(156, "command failed: Network is down (-100)")


class Permission(unittest.TestCase):
    """Several workers around one password prompt."""

    def run_with(self, script, workers=3):
        with tempfile.TemporaryDirectory() as folder:
            log = os.path.join(folder, "log")
            fake = os.path.join(folder, "elevate")
            with open(fake, "w", encoding="utf-8") as f:
                f.write(f"#!/bin/sh\necho x >> {log}\nsleep 0.4\n{script}\n")
            os.chmod(fake, 0o755)
            old = scanner.os.environ.get("WREN_ELEVATE")
            os.environ["WREN_ELEVATE"] = fake
            helper, results = scanner.Helper(), []

            def work():
                try:
                    helper.request("nosuch0", [], threading.Event())
                except scanner.ScanError as error:
                    results.append(str(error))
            try:
                threads = [threading.Thread(target=work) for _ in range(workers)]
                for t in threads:
                    t.start()
                for t in threads:
                    t.join(10)
            finally:
                helper.close()
                if old is None:
                    del os.environ["WREN_ELEVATE"]
                else:
                    os.environ["WREN_ELEVATE"] = old
            with open(log, encoding="utf-8") as f:
                return len(f.readlines()), results

    @unittest.skipIf(os.geteuid() == 0, "root needs no permission")
    def test_one_prompt(self):
        prompts, results = self.run_with('exec "$@"')
        self.assertEqual((prompts, results),
                         (1, ["The interface is gone."] * 3))
        prompts, results = self.run_with("exit 126")
        self.assertEqual((prompts, results),
                         (1, ["Administrator permission was not given."] * 3))


class Vendors(unittest.TestCase):
    def test_lookup(self):
        table = {"001122": "Acme Networks, Inc."}
        self.assertEqual(oui.lookup(table, "00:11:22:33:44:55"), "Acme Networks")
        self.assertEqual(oui.lookup(table, "02:11:22:33:44:55"), "(local)")
        self.assertEqual(oui.lookup(table, "00:99:22:33:44:55"), "")


class Contrast(unittest.TestCase):
    @staticmethod
    def ratio(a, b):
        def light(color):
            parts = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
                     for c in themes.rgb(color)]
            return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]
        high, low = sorted((light(a), light(b)), reverse=True)
        return (high + 0.05) / (low + 0.05)

    def test_readable(self):
        for t in themes.THEMES.values():
            pairs = [(t.text, t.surface), (t.text, t.raised), (t.muted, t.surface),
                     (t.muted, t.page), (t.on_accent, t.accent), (t.on_stop, t.stop)]
            for a, b in pairs:
                need = 7 if t.name == "light" else 4.5
                self.assertGreaterEqual(self.ratio(a, b), need, (t.name, a, b))
            for color in t.traces:
                need = 4.5 if t.name == "light" else 3
                self.assertGreaterEqual(self.ratio(color, t.surface), need,
                                        (t.name, color))


if __name__ == "__main__":
    unittest.main()
