#!/usr/bin/env python3
"""Deterministic pure-Python AIC3 writer (test fixture / format proof).
Real weights come from ai-core-colab/train_colab.py export_int8 — same format."""
import hashlib, json, math, random, struct, sys
CFG = dict(vocab=256, ctx=128, d=64, layers=2, heads=4, ffn=128)
def tensors(c):
    d, f = c["d"], c["ffn"]
    yield "tok.weight", (c["vocab"], d); yield "pos.weight", (c["ctx"], d)
    for L in range(c["layers"]):
        yield f"blocks.{L}.ln1.weight", (d,); yield f"blocks.{L}.ln1.bias", (d,)
        yield f"blocks.{L}.qkv.weight", (3*d, d); yield f"blocks.{L}.proj.weight", (d, d)
        yield f"blocks.{L}.ln2.weight", (d,); yield f"blocks.{L}.ln2.bias", (d,)
        yield f"blocks.{L}.fc.weight", (f, d); yield f"blocks.{L}.fc2.weight", (d, f)
    yield "lnf.weight", (d,); yield "lnf.bias", (d,)
def write(path, seed=42):
    rng = random.Random(seed); c = CFG; out = bytearray(b"AIC3")
    out += struct.pack("<6i", c["vocab"], c["ctx"], c["d"], c["layers"], c["heads"], c["ffn"])
    params = 0
    for name, dims in tensors(c):
        n = math.prod(dims); params += n
        if name.endswith("ln1.weight") or name.endswith("ln2.weight") or name == "lnf.weight":
            vals = [1.0]*n
        elif name.endswith(".bias"):
            vals = [0.0]*n
        else:
            vals = [rng.gauss(0, 0.05) for _ in range(n)]
        scale = (max(abs(v) for v in vals)/127) or 1e-8
        q = bytes((max(-127, min(127, round(v/scale))) & 0xFF) for v in vals)
        nb = name.encode()
        out += struct.pack("<B", len(nb)) + nb + struct.pack("<B", len(dims))
        out += struct.pack(f"<{len(dims)}i", *dims) + struct.pack("<f", scale) + q
    open(path, "wb").write(out)
    return {"bytes": len(out), "params": params, "cfg": c,
            "sha256": hashlib.sha256(bytes(out)).hexdigest()}
if __name__ == "__main__":
    print(json.dumps(write(sys.argv[1] if len(sys.argv) > 1 else "test-weights.bin")))
