CC ?= gcc
CFLAGS ?= -O2 -Wall -Wextra

all: ai_repl ai_core_freestanding.o

ai_repl: src/ai_repl.c src/ai_core.c src/ai_core.h
	$(CC) $(CFLAGS) -o $@ src/ai_repl.c src/ai_core.c -lm

ai_core_freestanding.o: src/ai_core.c src/ai_core.h
	$(CC) -O2 -ffreestanding -fno-pic -fno-pie -mcmodel=kernel -mno-red-zone -c src/ai_core.c -o $@

corpus:
	python3 corpus/make_corpus.py

train:
	python3 train.py --steps 900 --batch 4 --resume --minutes 55

eval:
	python3 eval.py weights_int8.bin

test:
	bash tests/run_tests.sh

clean:
	rm -f ai_repl ai_core_freestanding.o
