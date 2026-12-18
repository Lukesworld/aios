#!/usr/bin/env python3
"""Portable test entrypoint: python3 tools/run_tests.py [--build]
Runs syntax checks + site tests that need no restored binaries/network.
--build also runs ./build-v2.sh (needs gcc/ld/Pillow/DejaVu)."""
import subprocess, sys, pathlib
ROOT = pathlib.Path(__file__).resolve().parent.parent
def run(cmd):
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=ROOT, check=True)
for f in sorted((ROOT/"tools").glob("*.py")):
    run([sys.executable, "-m", "py_compile", str(f.relative_to(ROOT))])
for f in ["site/vcomputer-wasm.js","site/sw.js","site/worker-small.js","cloud/cloudflare-compute/worker.js","site/aios-terminal.js","site/vm-worker.js","tools/vendor_xterm.mjs"]:
    run(["node", "--check", f])
for t in ["site/keyboard-test.mjs","site/ime-test.mjs","site/llm-test.mjs","site/terminal-test.mjs"]:
    run(["node", t])
run([sys.executable, "tools/make_asset_manifest.py", "--check"])
if "--build" in sys.argv:
    run(["sh", "./build-v2.sh"])
print("ALL PORTABLE TESTS PASS")
