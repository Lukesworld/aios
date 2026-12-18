#!/bin/sh
# AIOS v0 reproducible build: kernel -> boot sector -> boot image -> ISO
set -e
cd "$(dirname "$0")"
mkdir -p build
CFLAGS="-ffreestanding -fno-pic -fno-pie -mno-red-zone -fno-stack-protector -O2 -Wall -Wextra -std=c17 -nostdlib"
gcc $CFLAGS -c src/kernel.c -o build/kernel.o
gcc $CFLAGS -c src/entry.S -o build/entry.o
ld -T src/linker.ld -o build/kernel.elf build/entry.o build/kernel.o
objcopy -O binary build/kernel.elf build/kernel.bin
KSIZE=$(stat -c%s build/kernel.bin)
echo "kernel.bin $KSIZE bytes"
as --defsym KERNEL_SIZE=$KSIZE -o build/boot.o src/boot.S
ld -Ttext 0x7c00 -o build/boot.elf build/boot.o
objcopy -O binary build/boot.elf build/boot.bin
BSIZE=$(stat -c%s build/boot.bin)
echo "boot.bin $BSIZE bytes"
[ "$BSIZE" = "512" ] || { echo "boot sector not 512"; exit 1; }
cat build/boot.bin build/kernel.bin > build/boot.img
python3 tools/mkiso.py build/boot.img build/aios-v0.iso README-AI.md
ls -l build/aios-v0.iso build/boot.img build/kernel.bin
sha256sum build/aios-v0.iso build/kernel.bin build/boot.img
