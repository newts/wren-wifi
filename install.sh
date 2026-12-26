#!/bin/sh
# Installs Wren WiFi.
#   sudo ./install.sh              for everyone, under /usr/local
#   ./install.sh --user            for you only, under ~/.local
#   add --uninstall to either one to remove it again
set -eu
cd "$(dirname "$0")"

user=no; remove=no
for arg in "$@"; do
    case $arg in
        --user) user=yes ;;
        --uninstall) remove=yes ;;
        *) sed -n '2,5s/^# *//p' "$0"; exit 1 ;;
    esac
done
if [ $user = yes ]; then
    prefix=$HOME/.local
else
    prefix=/usr/local
    [ "$(id -u)" = 0 ] || { echo "Run with sudo, or use --user." >&2; exit 1; }
fi

lib=$prefix/lib/wren-wifi
desktop=$prefix/share/applications/wren-wifi.desktop
icon=$prefix/share/icons/hicolor/scalable/apps/wren-wifi.svg
policy=/usr/share/polkit-1/actions/org.wrenwifi.scan.policy

rm -rf "$lib"
rm -f "$prefix/bin/wren-wifi" "$desktop" "$icon"
[ $user = yes ] || rm -f "$policy"
if [ $remove = yes ]; then
    echo "Removed. Settings stay in ~/.config/wren-wifi."
    exit 0
fi

install -d "$lib/wren_wifi" "$lib/libexec" "$lib/data" "$prefix/bin"
install -m 644 wren_wifi/*.py "$lib/wren_wifi/"
install -m 755 libexec/wren-wifi-helper "$lib/libexec/"
install -m 644 data/wren-wifi.svg "$lib/data/"
install -m 755 bin/wren-wifi "$prefix/bin/wren-wifi"
install -D -m 644 data/wren-wifi.svg "$icon"
install -d "$(dirname "$desktop")"
sed "s|^Exec=.*|Exec=$prefix/bin/wren-wifi|" data/wren-wifi.desktop > "$desktop"
chmod 644 "$desktop"
if [ $user = no ] && [ -d "$(dirname "$policy")" ]; then
    sed "s|@HELPER@|$lib/libexec/wren-wifi-helper|" \
        data/org.wrenwifi.scan.policy.in > "$policy"
    chmod 644 "$policy"
fi
gtk-update-icon-cache -q -t "$prefix/share/icons/hicolor" 2>/dev/null || true

echo "Installed. Start it from the menu or with: $prefix/bin/wren-wifi"
/usr/bin/python3 -c 'import gi, cairo; gi.require_version("Gtk", "3.0")' 2>/dev/null ||
    echo "Note: GTK 3 for Python is missing; see README.md."
command -v iw >/dev/null || [ -x /usr/sbin/iw ] || echo "Note: 'iw' is missing; see README.md."
