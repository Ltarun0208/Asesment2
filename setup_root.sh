#!/bin/sh
# Lets your user run exactly two read-only dmidecode commands without a password.
# Run: sudo sh setup_root.sh      Undo: sudo rm /etc/sudoers.d/hwbot
set -eu
user="${SUDO_USER:?run this with sudo}"
tmp=$(mktemp)
echo "$user ALL=(root) NOPASSWD: /usr/sbin/dmidecode -t 16, /usr/sbin/dmidecode -t 17" > "$tmp"
visudo -cf "$tmp"
install -m 0440 "$tmp" /etc/sudoers.d/hwbot
rm "$tmp"
echo "Done."
