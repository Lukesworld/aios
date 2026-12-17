#!/bin/sh
# AIOS one-command boot (Linux/macOS). Boots runtime/aios.iso in QEMU with
# a GUI window, serial shell on this terminal, persistent state disk.
# QEMU must be installed (apt install qemu-system-x86 / brew install qemu)
# or set AIOS_QEMU to a qemu-system-x86_64 binary. See README.md for the
# portable-bundle plan and QEMU licence notes before redistributing QEMU.
set -eu
DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ISO="$DIR/runtime/aios.iso"
STATE="$DIR/runtime/state.img"
RAM=${AIOS_RAM:-192}
QEMU=${AIOS_QEMU:-}
EXTRA=""
if [ -z "$QEMU" ] && [ -x "$HOME/workspace/tools/qemu-root/usr/bin/qemu-system-x86_64" ]; then
  R="$HOME/workspace/tools/qemu-root"
  QEMU="$R/usr/bin/qemu-system-x86_64"
  LD_LIBRARY_PATH="$R/usr/lib/x86_64-linux-gnu:$R/lib/x86_64-linux-gnu"
  QEMU_MODULE_DIR="$R/usr/lib/x86_64-linux-gnu/qemu"
  export LD_LIBRARY_PATH QEMU_MODULE_DIR
  EXTRA="-L $R/usr/share/qemu -L $R/usr/share/seabios"
fi
[ -n "$QEMU" ] || QEMU=$(command -v qemu-system-x86_64 || true)
[ -n "$QEMU" ] || { echo "QEMU not found. Install qemu-system-x86 or set AIOS_QEMU." >&2; exit 1; }
[ -f "$ISO" ] || { echo "Missing $ISO" >&2; exit 1; }
mkdir -p "$DIR/runtime"
if [ ! -f "$STATE" ]; then
  echo "Creating fresh 1MiB state disk: $STATE"
  dd if=/dev/zero of="$STATE" bs=1048576 count=1 status=none
fi
echo "Booting AIOS (GUI window + serial shell here; Ctrl-A X quits QEMU)"
# shellcheck disable=SC2086
exec "$QEMU" -machine accel=tcg -m "$RAM" -cdrom "$ISO" \
  -drive "file=$STATE,format=raw,if=ide,index=0" \
  -netdev user,id=n0 -device e1000,netdev=n0,romfile= \
  -serial mon:stdio $EXTRA "$@"
