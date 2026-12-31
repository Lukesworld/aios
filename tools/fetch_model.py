#!/usr/bin/env python3
"""Bounded verified parent acquisition; a fresh-run retry marker is emitted
ONLY when both actual curl executions encountered allowed transport failures."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
from resume_guard import HEX64, parse, sha, transient, wire


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def verify(path, pin, minimum):
    if not path.is_file() or path.is_symlink() or not minimum < path.stat().st_size <= 10_000_000_000:
        return False
    with path.open("rb") as f:
        if f.read(4) != b"GGUF":
            return False
    return digest(path) == pin


def fetch(url, target, pin, receipt, marker, shard, minimum=8_000_000_000,
          *, runner=subprocess.run, pause=time.sleep):
    if not HEX64.fullmatch(pin):
        raise ValueError("parent GGUF pin required")
    if not url.startswith("https://huggingface.co/") or "\n" in url or "\r" in url:
        raise ValueError("unapproved model URL")
    target.parent.mkdir(parents=True, exist_ok=True)
    if marker.exists():
        raise ValueError("unexpected stale retry marker")
    if target.exists():
        if verify(target, pin, minimum):
            return 0
        target.unlink()
    errors = []
    for n in range(2):
        fd, temp = tempfile.mkstemp(prefix=".weights-", dir=target.parent)
        os.close(fd)
        temp = Path(temp)
        try:
            result = runner(["curl", "--proto", "=https", "--proto-redir", "=https", "--max-filesize", "10000000000",
                             "-fsSL", "--connect-timeout", "20", "--max-time", "900", "--output", str(temp),
                             "--write-out", "%{http_code}", url], capture_output=True, check=False)
            code = result.returncode
            status = result.stdout.decode("ascii", errors="replace").strip()
            http = int(status) if re.fullmatch(r"[0-9]{3}", status) else -1
            if code == 0:
                if not verify(temp, pin, minimum):
                    print("parent GGUF validation failed; not retryable")
                    return 1
                os.replace(temp, target)
                print("parent GGUF verified")
                return 0
            if not transient(code, http):
                print("parent acquisition non-retryable", code, http)
                return 1
            errors.append({"curl_exit": code, "http": http})
            if n == 0:
                pause(5)
        finally:
            temp.unlink(missing_ok=True)
    # The marker is trustworthy only with the independently verified reservation
    # file in a normal evolve job. Other workflows may use fetch without marker.
    if receipt.is_file():
        raw = receipt.read_bytes()
        rec = parse(raw)
        if rec["strict"] is True and int(os.environ["GITHUB_RUN_ATTEMPT"]) == 1:
            record = {"schema": "aios-transient-acquire-v1", "run_id": int(os.environ["GITHUB_RUN_ID"]),
                      "attempt": 1, "source_commit": os.environ["GITHUB_SHA"], "shard": shard,
                      "receipt_sha256": sha(raw), "operation": "fetch-parent-gguf", "errors": errors}
            marker.parent.mkdir(parents=True, exist_ok=True)
            with marker.open("xb") as f:
                f.write(wire(record))
    print("parent acquisition transport failure exhausted bounded local retries")
    return 75


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--url", required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--sha256", required=True)
    p.add_argument("--receipt", default="reservation/receipt.json")
    p.add_argument("--marker", required=True)
    p.add_argument("--shard", type=int, required=True)
    a = p.parse_args()
    try:
        return fetch(a.url, Path(a.model), a.sha256, Path(a.receipt), Path(a.marker), a.shard)
    except (OSError, ValueError, KeyError, TypeError):
        print("parent acquisition failed closed without retry marker")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
