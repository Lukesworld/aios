# self/ — the missing half: model building itself, evolving self

Harness (workflows/notebook/eval/ledger) is the body. This package is
the self that evolves inside it. Pure stdlib, deterministic validators:
model proposes, code disposes. Workflow/secret/deploy/spend denied.

| Module | Evolves |
|---|---|
| architecture.py | adapter rank/targets, arch-search, tokenizer/vocab, context extension |
| curriculum.py | curriculum, self-distillation, external ground-truth floor, anti-collapse |
| memory_consolidation.py | episodic -> semantic -> weights, salience, decay |
| goals_eval.py | self-generated goals/tasks/evals, held-out contamination integrity |
| embodiment.py | builds/operates AIOS OS/terminal/keyboard/GUI/tools in repo+notebook |
| identity.py | identity continuity, checkpoint/restore transmutation, lineage |
| lifecycle.py | candidate->promoted/held/rolled-back, promotion gate, audit chain |
| dynamic_cycle.py | dynamic 5-60min cycle, system decides timeframe, learns from ledger |

Run: `python3 -m unittest discover -s self -p 'test_*.py'` and each
module `--self-test`. Wired into evolve admin shard + notebook final
cell + models/roles.json `self_evolution` role.
