import contextlib
import io
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest

import shared_memory as memory
import ledger

root = Path(__file__).resolve().parents[1]


class Guards(unittest.TestCase):
    def test_spoof(self):
        run = runpy.run_path(str(root / 'eval/eval.py'))['run_candidate']
        for code in ("print('ALL_TESTS_PASS');exit(0)",
                     "def add(a,b):\n import os\n os._exit(0)",
                     "def add(a,b): return 0"):
            self.assertFalse(run(code, 'assert add(2,3)==5')[0])

    def test_store(self):
        with tempfile.TemporaryDirectory() as td, contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit):
                memory.object_path(td, '../../etc/passwd')
            Path(td, 'objects').symlink_to('/tmp')
            with self.assertRaises(SystemExit):
                memory.object_path(td, 'a'*64)
            Path(td, 'objects').unlink()
            memory.put(td, __file__, 'test', 0)
            index = Path(td, 'index.jsonl')
            index.write_text(index.read_text().replace('"test"', '"changed"'))
            self.assertEqual(memory.sync(td, td+'-copy'), 1)
            with self.assertRaises(SystemExit):
                memory.put(td, __file__, 'test', 1)

    def test_brakes(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td,'ledger')
            def allowed(gen, budget=8, purpose='dispatch'):
                out = subprocess.check_output([sys.executable, str(root/'tools/brake.py'),
                    '--ledger', path, '--continuous', 'on', '--generation', str(gen),
                    '--daily-budget', str(budget), '--purpose', purpose])
                return json.loads(out)['allow']
            def append(gen, verdict):
                subprocess.check_output([sys.executable, str(root/'tools/ledger.py'),
                    '--ledger', path, '--generation', str(gen),
                    '--eval', json.dumps(dict(verdict=verdict))])
            self.assertTrue(allowed(0))                 # dispatch gen0
            append(0, 'RESERVED')                        # pushed before dispatch
            self.assertFalse(allowed(0))                 # duplicate dispatch refused
            self.assertTrue(allowed(0, purpose='reserve'))  # fleet may proceed
            self.assertFalse(allowed(1))                 # next not yet
            append(0, 'CYCLE_FAIL')
            self.assertFalse(allowed(1))                 # failure backoff
            path.write_text(path.read_text().replace('CYCLE_FAIL','CYCLE'))
            with self.assertRaises(ValueError):          # tamper fail-closed
                ledger.load(path)
            path.unlink()
            append(0, 'RESERVED'); append(0, 'CYCLE')
            self.assertTrue(allowed(1))                  # NEXT dispatchable
            self.assertFalse(allowed(1, budget=1))       # daily budget: 1 reserved today
            append(1, 'RESERVED')
            self.assertFalse(allowed(1))                 # reserved: no re-dispatch
            self.assertTrue(allowed(1, purpose='reserve'))

    def test_adapter_cmd_and_curate(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('ms', root/'data/model_shard.py')
        ms = importlib.util.module_from_spec(spec); spec.loader.exec_module(ms)
        cmd = ms.build_cmd('llama-cli', 'parent.gguf', 'p', 10, 'adapter.gguf')
        self.assertEqual(cmd[cmd.index('--lora')+1], 'adapter.gguf')
        self.assertNotIn('--lora', ms.build_cmd('llama-cli', 'parent.gguf', 'p', 10))
        good = {'text': 'x'*40, 'rung': 'model-14b'}
        self.assertEqual(ms.deterministic_verdict(good)[0], 'APPROVE')
        self.assertEqual(ms.deterministic_verdict({**good, 'rung': 'deterministic-fallback'})[0], 'REJECT')
        self.assertEqual(ms.parse_verdict('REJECT\nbad', good)[0], 'REJECT')
        self.assertEqual(ms.parse_verdict('garbage', good)[0], 'APPROVE')

    def test_eval_tiered(self):
        held = [json.loads(l) for l in open(root/'eval/heldout.jsonl')]
        self.assertEqual(len(held), 20)
        tiers = {}
        for t in held: tiers[t['tier']] = tiers.get(t['tier'], 0) + 1
        self.assertEqual(tiers, {'easy': 5, 'medium': 8, 'hard': 7})

if __name__ == '__main__':
    unittest.main()
