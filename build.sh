#!/bin/sh
# AIOS v1 reproducible build: kernel+AI weights+corpus -> ISO + state image
set -e
cd "$(dirname "$0")"
mkdir -p build
python3 tools/make_font.py
head -c 16384 ai-core/corpus/corpus.txt > build/corpus.bin
CFLAGS="-ffreestanding -fno-pic -fno-pie -mno-red-zone -fno-stack-protector -O2 -Wall -Wextra -std=c17 -nostdlib -fno-builtin"
for f in kernel base gui net disk ai; do
  gcc $CFLAGS -c src/$f.c -o build/$f.o
done
gcc $CFLAGS -c ai-core/src/ai_core.c -o build/ai_core.o
gcc $CFLAGS -c src/entry.S -o build/entry.o
gcc $CFLAGS -c src/blobs.S -o build/blobs.o
ld -T src/linker.ld -o build/kernel.elf build/entry.o build/kernel.o build/base.o build/gui.o build/net.o build/disk.o build/ai.o build/ai_core.o build/blobs.o
objcopy -O binary build/kernel.elf build/kernel.bin
KSIZE=$(stat -c%s build/kernel.bin)
echo "kernel.bin $KSIZE bytes"
[ "$KSIZE" -lt 540000 ] || { echo "kernel too big for boot load"; exit 1; }
as --defsym KERNEL_SIZE=$KSIZE -o build/boot.o src/boot.S
ld -Ttext 0x7c00 -o build/boot.elf build/boot.o
objcopy -O binary build/boot.elf build/boot.bin
BSIZE=$(stat -c%s build/boot.bin)
echo "boot.bin $BSIZE bytes"
[ "$BSIZE" = "512" ] || { echo "boot sector not 512"; exit 1; }
cat build/boot.bin build/kernel.bin > build/boot.img
python3 tools/mkiso.py build/boot.img build/aios-v1.iso README-AI.md
[ -f build/state.img ] || dd if=/dev/zero of=build/state.img bs=1024 count=1024 2>/dev/null
ls -l build/aios-v1.iso build/boot.img build/kernel.bin build/state.img
sha256sum build/aios-v1.iso build/kernel.bin build/state.img
