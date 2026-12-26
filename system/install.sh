#!/bin/sh
# SPDX-License-Identifier: MIT
# Installs the udev rule and the systemd service. Run it as your normal user; it asks for sudo.
#   system/install.sh            install
#   system/install.sh --show     print what would be installed, change nothing
#   system/install.sh --remove   uninstall (your readings and settings stay)
set -eu
here=$(cd "$(dirname "$0")" && pwd)
rule=/etc/udev/rules.d/70-usb-health-meters.rules
unit=/etc/systemd/system/usb-health-meters@.service

if [ "$(id -u)" = 0 ]; then echo "run it as your normal user, without sudo" >&2; exit 1; fi

if [ "${1:-}" = --remove ]; then
    sudo rm -f "$rule" "$unit"
    sudo udevadm control --reload-rules
    sudo systemctl daemon-reload
    echo "removed"
    exit 0
fi

program=$(command -v usb-health-meters) || { echo "usb-health-meters is not installed: see the README" >&2; exit 1; }
getent group plugdev >/dev/null || { echo "this system has no 'plugdev' group: create it with 'sudo groupadd plugdev'" >&2; exit 1; }
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
sed -e "s|@USER@|$(id -un)|" -e "s|@UID@|$(id -u)|" -e "s|@PROGRAM@|$program|" -e "s|@DATA@|${XDG_DATA_HOME:-$HOME/.local/share}|" -e "s|@CONFIG@|${XDG_CONFIG_HOME:-$HOME/.config}|" \
    "$here/usb-health-meters@.service" > "$tmp"

if [ "${1:-}" = --show ]; then
    echo "### $unit"; cat "$tmp"; echo; echo "### $rule"; cat "$here/70-usb-health-meters.rules"
    exit 0
fi

sudo install -m 644 "$tmp" "$unit"
sudo install -m 644 "$here/70-usb-health-meters.rules" "$rule"
sudo systemctl daemon-reload
sudo udevadm control --reload-rules
id -nG | tr ' ' '\n' | grep -qx plugdev || echo "add yourself to the group and log in again: sudo usermod -aG plugdev $(id -un)"
echo "installed: plug the meter in, then look at: journalctl -u 'usb-health-meters@*' -n 20"
