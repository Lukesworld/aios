CC ?= gcc
CFLAGS ?= -O2 -std=c17 -Wall -Wextra
all: ai_repl
ai_repl: src/ai_repl.c src/ai_core.c src/ai_core.h
	$(CC) $(CFLAGS) -o $@ src/ai_repl.c src/ai_core.c
# freestanding object for kernel builders (no libc symbols expected)
ai_core_freestanding.o: src/ai_core.c src/ai_core.h
	$(CC) -O2 -std=c17 -ffreestanding -fno-pic -fno-pie -fno-stack-protector -mno-red-zone -mcmodel=kernel -c -o $@ src/ai_core.c
clean:
	rm -f ai_repl ai_core_freestanding.o
