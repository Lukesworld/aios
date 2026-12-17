#!/bin/bash
# ai-core v2 tests. Exit 0 = all pass.
set -u
cd "$(dirname "$0")/.."
fail=0
echo "== gradcheck =="
python3 train.py --gradcheck | tail -1 || fail=1
echo "== build repl + freestanding =="
make -s ai_repl ai_core_freestanding.o || fail=1
echo "== undefined symbols (expect none) =="
undef=$(nm -u ai_core_freestanding.o)
echo "${undef:-(none)}"
[ -n "$undef" ] && fail=1
echo "== repl greedy smoke (int8) =="
printf '/temp 0\nwhat is the ledger?\nwhat is qpu12?\n/quit\n' | timeout 300 ./ai_repl weights_int8.bin || fail=1
echo "== determinism (seed 7 temp 0.7 twice) =="
printf '/seed 7\n/temp 0.7\nwhat is the ledger?\n/quit\n' | timeout 300 ./ai_repl weights_int8.bin > /tmp/v2_det1.txt
printf '/seed 7\n/temp 0.7\nwhat is the ledger?\n/quit\n' | timeout 300 ./ai_repl weights_int8.bin > /tmp/v2_det2.txt
if diff -q /tmp/v2_det1.txt /tmp/v2_det2.txt >/dev/null; then echo "deterministic PASS"; else echo "deterministic FAIL"; fail=1; fi
echo "== bench =="
timeout 300 ./ai_repl weights_int8.bin --bench || fail=1
echo "tests exit=$fail"
exit $fail
