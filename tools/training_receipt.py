"""Local candidate receipt only: hashes, bounded telemetry and expected context.
Not proof of training authenticity. No publication or promotion.
"""
from pathlib import Path
import hashlib
import json
import math
import os
import re

MAX_MANIFEST = 16 * 1024
MAX_ADAPTER_FILE = 512 * 1024 * 1024
REQUIRED = {"adapter_config.json", "adapter_model.safetensors"}
RUNG_MODELS = {
    "14B-NF4": "Qwen/Qwen2.5-Coder-14B-Instruct",
    "7B-NF4": "Qwen/Qwen2.5-Coder-7B-Instruct",
    "14B-int8": "Qwen/Qwen2.5-Coder-14B-Instruct",
}
CTX_FIELDS = ("generation", "dataset_sha256", "source_commit", "run_id",
              "dataset_source", "source_dataset_sha256", "model", "rung")
RECEIPT_FIELDS = set(CTX_FIELDS) | {"schema", "steps", "training_loss", "adapter_files", "verdict"}

def _hex(s, n):
    return type(s) is str and re.fullmatch("[0-9a-f]{%d}" % n, s) is not None

def _context(c):
    if set(c) != set(CTX_FIELDS):
        raise ValueError("wrong context fields")
    if type(c["generation"]) is not int or not 0 <= c["generation"] < 2**63:
        raise ValueError("invalid generation")
    for key, n in (("dataset_sha256", 64), ("source_commit", 40), ("run_id", 32)):
        if not _hex(c[key], n):
            raise ValueError("invalid " + key)
    if c["dataset_source"] == "fleet-dataset":
        if not _hex(c["source_dataset_sha256"], 64):
            raise ValueError("invalid fleet digest")
    elif c["dataset_source"] == "seed-fallback":
        if c["source_dataset_sha256"] is not None or c["generation"] != 0:
            raise ValueError("invalid seed context")
    else:
        raise ValueError("invalid dataset source")
    if type(c["rung"]) is not str or RUNG_MODELS.get(c["rung"]) != c["model"]:
        raise ValueError("wrong model or rung")
    return dict(c)

def _measure(steps, loss):
    if type(steps) is not int or not 1 <= steps <= 1_000_000:
        raise ValueError("missing or invalid measured steps")
    if type(loss) not in (float, int) or not math.isfinite(loss) or loss < 0:
        raise ValueError("missing or invalid measured loss")
    return float(loss)

def _files(adapter_dir):
    adapter = Path(adapter_dir)
    if adapter.is_symlink() or not adapter.is_dir():
        raise ValueError("missing or linked adapter dir")
    result = {}
    for name in sorted(REQUIRED):
        p = adapter / name
        if p.is_symlink() or not p.is_file():
            raise ValueError("missing or linked adapter file: " + name)
        digest = hashlib.sha256()
        total = 0
        with p.open("rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                total += len(chunk)
                if total > MAX_ADAPTER_FILE:
                    raise ValueError("adapter file exceeds size cap")
                digest.update(chunk)
        if not total:
            raise ValueError("empty adapter file")
        result[name] = {"sha256": digest.hexdigest(), "bytes": total}
    return result

def create_receipt(context, steps, loss, adapter_dir, path):
    """Call only after trainer.train() and trainer.save_model() returned."""
    record = {"schema": "aios-training-return-v1", **_context(context),
              "steps": steps, "training_loss": _measure(steps,loss),
              "adapter_files": _files(adapter_dir), "verdict": "HOLD_PARENT"}
    content = json.dumps(record, sort_keys=True, indent=2, allow_nan=False).encode() + b"\n"
    if len(content) > MAX_MANIFEST:
        raise ValueError("oversize receipt")
    # Exclusive create: preserve the old receipt if a path already exists.
    with Path(path).open("xb") as f:
        f.write(content); f.flush(); os.fsync(f.fileno())
    return record

def verify_receipt(path, adapter_dir, expected_context):
    """Check bytes against externally retained context; no inferred authenticity."""
    expected = _context(expected_context)
    p = Path(path)
    if p.is_symlink() or not p.is_file():
        raise ValueError("receipt missing or linked")
    def unique_pairs(pairs):
        out = {}
        for k,v in pairs:
            if k in out: raise ValueError("duplicate field")
            out[k] = v
        return out
    with p.open("rb") as f:
        content = f.read(MAX_MANIFEST+1)
    if len(content) > MAX_MANIFEST: raise ValueError("oversize receipt")
    r = json.loads(content, object_pairs_hook=unique_pairs)
    if type(r) is not dict or set(r) != RECEIPT_FIELDS:
        raise ValueError("wrong receipt fields")
    actual = _context({key: r[key] for key in CTX_FIELDS})
    if actual != expected or r["schema"] != "aios-training-return-v1" or r["verdict"] != "HOLD_PARENT":
        raise ValueError("stale or wrong candidate")
    _measure(r["steps"], r["training_loss"])
    if r["adapter_files"] != _files(adapter_dir):
        raise ValueError("adapter hash mismatch")
    return r
