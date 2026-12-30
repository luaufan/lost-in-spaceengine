#!/usr/bin/env bash
# Optional rootless installer for Xvfb, VirtualGL, and matchbox-window-manager on Debian/Ubuntu.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEPS="$ROOT_DIR/.deps"
mkdir -p "$DEPS/debs" "$DEPS/root"
cd "$DEPS/debs"

if [ ! -x "$DEPS/root/usr/bin/Xvfb" ]; then
  apt-get download xvfb
  dpkg-deb -x xvfb_*.deb "$DEPS/root"
fi

if [ ! -x "$DEPS/root/usr/bin/matchbox-window-manager" ]; then
  apt-get download matchbox-window-manager libmatchbox1
  dpkg-deb -x matchbox-window-manager_*.deb "$DEPS/root"
  dpkg-deb -x libmatchbox1_*.deb "$DEPS/root"
fi

if [ ! -f "$DEPS/root/usr/lib/libvglfaker.so" ]; then
  curl -fsSL -o virtualgl.deb \
    "https://github.com/VirtualGL/virtualgl/releases/download/3.1.5/virtualgl_3.1.5_amd64.deb"
  dpkg-deb -x virtualgl.deb "$DEPS/root"
fi

echo "Installed user-space Xvfb, matchbox-window-manager, and VirtualGL into $DEPS/root"
