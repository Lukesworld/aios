CC ?= gcc
CFLAGS ?= -O2 -Wall -Wextra -std=c11
SRC = src/fb.c src/snake.c src/calc.c src/paint.c src/synth.c src/qpu20.c

all: build/test_all build/harness build/qpu_bench freestanding-check

build/test_all: tests/test_all.c $(SRC)
	@mkdir -p build screenshots audio
	$(CC) $(CFLAGS) -o $@ tests/test_all.c $(SRC) -lm

build/harness: host/harness.c $(SRC)
	@mkdir -p build screenshots audio
	$(CC) $(CFLAGS) -o $@ host/harness.c $(SRC)

build/qpu_bench: host/qpu_bench.c src/fb.c src/qpu20.c
	@mkdir -p build
	$(CC) $(CFLAGS) -o $@ host/qpu_bench.c src/fb.c src/qpu20.c

# Modules must compile freestanding with no libc references.
freestanding-check:
	@mkdir -p build/fs
	@for f in fb snake calc paint synth qpu20; do \
	  $(CC) -O2 -Wall -Wextra -std=c11 -ffreestanding -fno-builtin \
	    -c src/$$f.c -o build/fs/$$f.o || exit 1; \
	done
	@echo "non-internal undefined symbols (expect none; gp_* cross-refs OK):"
	@if nm -u build/fs/*.o | awk '$$1=="U"{print $$2}' | grep -v '^gp_' \
	    | grep .; then echo "FAIL: libc dependency"; exit 1; \
	 else echo "  (none)"; fi
	@echo "freestanding-check OK"

test: build/test_all
	./build/test_all

shots: build/harness
	./build/harness screenshots audio
	python3 host/ppm2png.py screenshots/*.ppm

bench: build/qpu_bench
	./build/qpu_bench

clean:
	rm -rf build
