#!/bin/sh
set -eu; cd "$(dirname "$0")"
SRC=$HOME/workspace/ai-computer-iso
mkdir -p iso-root/boot iso-root/isolinux
gcc -O2 -static -o rootfs/bin/aios-gui src/gui.c; strip rootfs/bin/aios-gui
gcc -O2 -static -o rootfs/bin/ai $HOME/workspace/ai-os/ai-core-v2/src/ai_repl.c $HOME/workspace/ai-os/ai-core-v2/src/ai_core.c -I$HOME/workspace/ai-os/ai-core-v2/src -lm; strip rootfs/bin/ai
cp $HOME/workspace/ai-os/ai-core-v2/weights_int8.bin rootfs/usr/share/aios/
# Nested virtual computer (built this morning) inside optimized Linux edition
gcc -O2 -static -o rootfs/bin/vcomputer $HOME/workspace/aios-site/wasm-track/vcomputer.c $HOME/workspace/aios-site/wasm-track/native_main.c -lm; strip rootfs/bin/vcomputer
mkdir -p rootfs/usr/share/aios/vcomputer
cp $HOME/workspace/aios-site/guest.img rootfs/usr/share/aios/vcomputer/guest-v2.img
cp $HOME/workspace/aios-site/state.img rootfs/usr/share/aios/vcomputer/state.img
chmod +x rootfs/bin/vcomputer-nested rootfs/bin/vcomputer
chmod +x rootfs/init
python3 src/mkcpio.py rootfs iso-root/boot/initramfs.cpio
gzip -9 -f iso-root/boot/initramfs.cpio; mv iso-root/boot/initramfs.cpio.gz iso-root/boot/initramfs.gz
cp $SRC/downloads/vmlinuz-virt iso-root/boot/vmlinuz
cp $SRC/downloads/isolinux.bin $SRC/downloads/ldlinux.c32 iso-root/isolinux/
printf 'DEFAULT aios\nPROMPT 0\nTIMEOUT 10\nLABEL aios\n  KERNEL /BOOT/VMLINUZ\n  INITRD /BOOT/INITRAMFS.GZ\n  APPEND console=tty0 console=ttyS0,115200 quiet loglevel=3\n' > iso-root/isolinux/isolinux.cfg
python3 src/mkiso.py iso-root aios-linux.iso $SRC/downloads/isohdpfx.bin
ls -lh aios-linux.iso; sha256sum aios-linux.iso
