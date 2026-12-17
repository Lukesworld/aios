#!/bin/sh
# Receipts: fixed prompts/seeds, greedy + sampled, float + int8, bench.
set -e
cd "$(dirname "$0")/.."
make -s clean all ai_core_freestanding.o
echo "== undefined symbols (freestanding, expect none) =="
nm -u ai_core_freestanding.o || true
echo "== gradcheck =="
python3 train.py --gradcheck | tail -1
for W in weights.bin weights_int8.bin; do
  echo "== REPL $W (seed 42 temp 0 greedy via /temp 0) =="
  printf '/temp 0\nwhat is the ledger\nwhat is qpu12\nhow do i run a program\n/explain\n/cmd check memory\n/cmd run the quantum demo\n/ledger seq=0 BOOT seq=1 GROVER_RUN seq=2 PROGRAM_COMMIT seq=3 SEAL\n/quit\n' | ./ai_repl "$W"
  echo "exit=$?"
done
echo "== sampled seed 7 temp 0.7 (twice, must match) =="
printf '/seed 7\n/temp 0.7\nwhat is the gui\n/quit\n' | ./ai_repl weights.bin > /tmp/ai_sample1.txt
printf '/seed 7\n/temp 0.7\nwhat is the gui\n/quit\n' | ./ai_repl weights.bin > /tmp/ai_sample2.txt
diff /tmp/ai_sample1.txt /tmp/ai_sample2.txt && echo "deterministic: identical"
cat /tmp/ai_sample1.txt
echo "== bench =="
./ai_repl weights.bin --bench
./ai_repl weights_int8.bin --bench
sha256sum weights.bin weights_int8.bin corpus/corpus.txt
ls -l weights.bin weights_int8.bin ai_repl
