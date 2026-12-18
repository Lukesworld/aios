#!/bin/sh
# AIOS v2 reproducible build: refined GUI edition -> aios-v2.iso
# Objects live in build/v2/ so the v1 ISO and objects stay untouched.
set -e
cd "$(dirname "$0")"
mkdir -p build/v2
python3 tools/make_font.py
python3 tools/make_media.py
head -c 16384 ai-core/corpus/corpus.txt > build/corpus.bin
CFLAGS="-ffreestanding -fno-pic -fno-pie -mno-red-zone -fno-stack-protector -O2 -Wall -Wextra -std=c17 -nostdlib -fno-builtin"
for f in kernel base gui net disk ai media crypto httpd httpd_os_glue sched elf_loader fb snake calc paint synth qpu20; do
  # base/crypto: no SSE — emulator movaps path returned zero hashes (17 Dec defect)
  case $f in base|crypto) gcc $CFLAGS -mno-sse -mno-mmx -c src/$f.c -o build/v2/$f.o;;
  *) gcc $CFLAGS -c src/$f.c -o build/v2/$f.o;; esac
done
cp ai-core-v2/weights_int8.bin build/AIWEIGHTS
gcc $CFLAGS -c ai-core-v2/src/ai_core.c -o build/v2/ai_core.o
gcc $CFLAGS -c src/entry.S -o build/v2/entry.o
gcc $CFLAGS -c src/blobs.S -o build/v2/blobs.o
gcc $CFLAGS -c src/blobs_media.S -o build/v2/blobs_media.o build/v2/crypto.o build/v2/httpd.o build/v2/httpd_os_glue.o build/v2/sched.o build/v2/elf_loader.o build/v2/fb.o build/v2/snake.o build/v2/calc.o build/v2/paint.o build/v2/synth.o build/v2/qpu20.o
ld -T src/linker.ld -o build/v2/kernel.elf build/v2/entry.o build/v2/kernel.o build/v2/base.o build/v2/gui.o build/v2/net.o build/v2/disk.o build/v2/ai.o build/v2/ai_core.o build/v2/media.o build/v2/blobs.o build/v2/blobs_media.o build/v2/crypto.o build/v2/httpd.o build/v2/httpd_os_glue.o build/v2/sched.o build/v2/elf_loader.o build/v2/fb.o build/v2/snake.o build/v2/calc.o build/v2/paint.o build/v2/synth.o build/v2/qpu20.o
objcopy -O binary build/v2/kernel.elf build/v2/kernel.bin
KSIZE=$(stat -c%s build/v2/kernel.bin)
echo "kernel.bin $KSIZE bytes"
[ "$KSIZE" -lt 900000 ] || { echo "kernel too big for boot load"; exit 1; }
as --defsym KERNEL_SIZE=$KSIZE -o build/v2/boot.o src/boot.S
ld -Ttext 0x7c00 -o build/v2/boot.elf build/v2/boot.o
objcopy -O binary build/v2/boot.elf build/v2/boot.bin
BSIZE=$(stat -c%s build/v2/boot.bin)
echo "boot.bin $BSIZE bytes"
[ "$BSIZE" = "512" ] || { echo "boot sector not 512"; exit 1; }
cat build/v2/boot.bin build/v2/kernel.bin > build/v2/boot.img
python3 tools/mkiso.py build/v2/boot.img build/aios-v2.iso README-AI-V2.md build/AIWEIGHTS
[ -f build/state-v2.img ] || python3 tools/seed_state_v2.py
ls -l build/aios-v2.iso build/v2/boot.img build/v2/kernel.bin build/state-v2.img
sha256sum build/aios-v2.iso build/v2/kernel.bin build/state-v2.img build/aios-v1.iso
