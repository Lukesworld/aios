#!/usr/bin/env python3
"""Start one official Colab CLI CPU session, prove an AIOS boot, recover disk.

Run on a trusted Linux/macOS host with ``google-colab-cli`` installed. The
first OAuth login belongs to the user; no tokens enter the AIOS webpage.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
REMOTE = "/content/aios-cpu-proof"


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def run(*args):
    subprocess.run(["colab", *args], check=True)


def verify(out):
    receipt = json.loads((out / "receipt.json").read_text(encoding="utf-8"))
    state = out / "restored-state.img"
    if (receipt.get("ready") is not True or receipt.get("disk_roundtrip") is not True
            or receipt.get("desktop_pixels", 0) < 100_000):
        raise RuntimeError("Colab did not prove GUI boot and disk recovery")
    if state.stat().st_size != receipt.get("disk_bytes") or sha256(state) != receipt.get("disk_sha256"):
        raise RuntimeError("Downloaded state does not match Colab receipt")
    # Known input hashes from the 17 Dec 2026 public build. The Colab job
    # refuses to run if any of its inputs change without a review.
    from importlib.util import module_from_spec, spec_from_file_location
    spec = spec_from_file_location("aios_boot_cpu", ROOT / "colab" / "boot_cpu.py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    if receipt.get("input_sha256") != module.EXPECTED:
        raise RuntimeError("Colab ran a different build from the pinned inputs")
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "build" / "colab-cpu-proof")
    parser.add_argument("--existing", help="Reuse an already authorised Colab CLI session")
    parser.add_argument("--keep", action="store_true", help="Leave a new runtime running after proof")
    args = parser.parse_args()
    if not shutil.which("colab"):
        parser.error("Install the official google-colab-cli on this trusted Linux/macOS host first")
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    session = args.existing or "aios-" + uuid.uuid4().hex[:10]
    created = False
    try:
        if not args.existing:
            run("new", "-s", session)  # CPU runtime: no GPU requested or assumed.
            created = True
        run("exec", "-s", session, "-f", str(ROOT / "colab" / "boot_cpu.py"))
        run("download", "-s", session, REMOTE + "/receipt.json", str(out / "receipt.json"))
        run("download", "-s", session, REMOTE + "/restored-state.img", str(out / "restored-state.img"))
        receipt = verify(out)
        print("Verified Colab CPU boot + disk recovery:", out)
        print("Desktop pixels:", receipt["desktop_pixels"], "saved disk SHA-256:", receipt["disk_sha256"])
    finally:
        if created and not args.keep:
            run("stop", "-s", session)


if __name__ == "__main__":
    main()
