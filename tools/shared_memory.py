#!/usr/bin/env python3
"""Content-addressed shared memory for the encapsulated fleet.

Mechanism, plainly: there is no shared RAM and no pooled VRAM across
GitHub Actions runners or between runners and Colab. Each runner is an
isolated VM (16GB RAM, no GPU); VRAM exists only inside the Colab T4
machine and is addressable only by processes on that machine. Token-by-
token tensor parallelism across NAT-bound ephemeral runners is not
viable (latency/bandwidth), so "shared memory" here is a shared,
hash-verified artefact store that every node reads/writes in batch:

  objects/<sha256[:2]>/<sha256>   immutable content-addressed objects
  index.jsonl                     append-only, hash-chained index;
                                  each entry links object hash, kind,
                                  generation and the previous index hash,
                                  and is mirrored into the generation
                                  ledger (tools/ledger.py artefact_hash).

The same on-disk format is used on every backend, so sync is just
copying missing objects between directories with hash verification:
  1. repo orphan branch `shared-memory` (persistence point: repo;
     created once by a human, fleet pushes objects+index only)
  2. Actions cache restore dir (hot copy, 10GB/repo cap shared with
     the 14B GGUF weights entry -- see README disk/cache math)
  3. Actions artefacts (per-run transport between matrix shards and
     the assemble job; 90-day default retention, not persistence)
  4. Drive mirror dir (persistence point: Drive, via Colab pre-mounted
     Drive or manual sync; no credential automation)

Writes are atomic (temp file in store, fsync, rename; temp deleted on
consumption/failure). Reads re-hash and refuse mismatches. Identical
content deduplicates to one object. Model output is untrusted input:
objects are data, never executed by this tool.
"""
import re, fcntl
from pathlib import Path
import argparse, hashlib, json, os, shutil, sys, tempfile, time

def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

def object_path(store, digest):
    if not isinstance(digest,str) or not re.fullmatch("[a-f0-9]{64}",digest):
        raise SystemExit("invalid digest")
    path=Path(store,"objects",digest[:2],digest)
    if path.resolve()!=path.absolute(): raise SystemExit("unsafe object path")
    return str(path)

def index_entries(store):
    path = os.path.join(store, "index.jsonl")
    if Path(path).resolve()!=Path(path).absolute(): raise SystemExit("unsafe index")
    if not os.path.exists(path):
        return []
    with open(path) as f:
        entries=[]
        for line in f:
            if not line.endswith("\n"): raise ValueError("truncated index")
            entries.append(json.loads(line))
        if not entries: raise ValueError("empty index")
        return entries

def entry_hash(e):
    body = {k: v for k, v in e.items() if k != "entry_hash"}
    return sha256_bytes(json.dumps(body, sort_keys=True).encode())

def put(store, src, kind, generation):
    if Path(store).resolve()!=Path(store).absolute(): raise SystemExit("unsafe store")
    os.makedirs(store,exist_ok=True)
    fd=os.open(store,os.O_DIRECTORY|os.O_RDONLY)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX)
        return _put_locked(store,src,kind,generation)
    finally:
        os.close(fd)

def _put_locked(store,src,kind,generation):
    if index_entries(store) and verify(store): raise SystemExit("invalid store")
    digest = sha256_file(src)
    dest = object_path(store, digest)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if os.path.exists(dest):
        if sha256_file(dest) != digest:
            raise SystemExit(f"corrupt existing object {digest}")
    else:
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(dest), prefix=".put-")
        try:
            with os.fdopen(fd, "wb") as out, open(src, "rb") as inp:
                shutil.copyfileobj(inp, out)
                out.flush(); os.fsync(out.fileno())
            if sha256_file(tmp) != digest:
                raise SystemExit("hash mismatch during put; temp discarded")
            os.rename(tmp, dest)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)  # consumed/failed -> gone now
    entries = index_entries(store)
    entry = {"hash": digest, "size": os.path.getsize(dest), "kind": kind,
             "generation": generation, "ts": int(time.time()),
             "prev": entries[-1]["entry_hash"] if entries else "GENESIS"}
    entry["entry_hash"] = entry_hash(entry)
    with open(os.path.join(store, "index.jsonl"), "a") as f:
        f.write(json.dumps(entry, sort_keys=True) + "\n")
        f.flush(); os.fsync(f.fileno())
    print(json.dumps(entry, sort_keys=True))
    return 0

def get(store, digest, out):
    src = object_path(store, digest)
    if not os.path.exists(src):
        print(json.dumps({"error": "object missing", "hash": digest}))
        return 1
    if sha256_file(src) != digest:
        print(json.dumps({"error": "hash mismatch, refusing", "hash": digest}))
        return 1
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(out)),
                                prefix=".get-")
    try:
        with os.fdopen(fd, "wb") as sink, open(src, "rb") as inp:
            shutil.copyfileobj(inp, sink)
            sink.flush(); os.fsync(sink.fileno())
        if sha256_file(tmp) != digest:
            raise SystemExit("hash mismatch during get; temp discarded")
        os.rename(tmp, out)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    print(json.dumps({"hash": digest, "out": out, "size": os.path.getsize(out)}))
    return 0

def verify(store):
    if not os.path.isfile(os.path.join(store,"index.jsonl")): return 1
    entries = index_entries(store)
    prev = "GENESIS"
    for e in entries:
        if e.get("prev") != prev or entry_hash(e) != e.get("entry_hash"):
            print(json.dumps({"verify": "FAIL", "at": e.get("hash")}))
            return 1
        path = object_path(store, e["hash"])
        if not os.path.exists(path) or os.path.getsize(path)!=e["size"] or sha256_file(path) != e["hash"]:
            print(json.dumps({"verify": "FAIL", "missing_or_corrupt": e["hash"]}))
            return 1
        prev = e["entry_hash"]
    print(json.dumps({"verify": "OK", "entries": len(entries), "head": prev}))
    return 0

def sync(src_store, dst_store):
    """Copy missing objects src->dst, hash-verified; index appended only
    for objects actually transferred (dst chain stays self-consistent)."""
    if verify(src_store) or (index_entries(dst_store) and verify(dst_store)): return 1
    moved = 0
    for e in index_entries(src_store):
        if any(all(x[k]==e[k] for k in ("hash","kind","generation")) for x in index_entries(dst_store)):
            continue
        tmp = None
        try:
            fd, tmp = tempfile.mkstemp(prefix="sync-")
            os.close(fd)
            if get(src_store, e["hash"], tmp) != 0:
                return 1
            put(dst_store, tmp, e["kind"], e["generation"])
            moved += 1
        finally:
            if tmp and os.path.exists(tmp):
                os.unlink(tmp)  # consumed -> gone now
    print(json.dumps({"synced": moved}))
    return verify(dst_store)

def self_test():
    with tempfile.TemporaryDirectory() as td:
        a, b = os.path.join(td, "a"), os.path.join(td, "b")
        src = os.path.join(td, "row.jsonl")
        open(src, "w").write('{"text":"same model builds itself"}\n')
        assert put(a, src, "dataset", 0) == 0
        digest = sha256_file(src)
        assert put(a, src, "dataset", 0) == 0  # dedupe, second index entry
        out = os.path.join(td, "out.jsonl")
        assert get(a, digest, out) == 0
        assert open(out).read() == open(src).read()
        assert verify(a) == 0
        assert sync(a, b) == 0 and verify(b) == 0
        # tamper detection
        with open(object_path(b, digest), "a") as f:
            f.write("x")
        assert verify(b) == 1
        assert get(b, digest, out) == 1
    print(json.dumps({"self_test": "PASS"}))
    return 0

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--store", default="shared-memory")
    p.add_argument("--self-test", action="store_true")
    sub = p.add_subparsers(dest="cmd")
    pp = sub.add_parser("put"); pp.add_argument("file")
    pp.add_argument("--kind", default="artefact")
    pp.add_argument("--generation", type=int, default=0)
    gp = sub.add_parser("get"); gp.add_argument("hash"); gp.add_argument("--out", required=True)
    sub.add_parser("verify")
    sp = sub.add_parser("sync"); sp.add_argument("--to", required=True)
    sub.add_parser("list")
    a = p.parse_args()
    if a.self_test:
        return self_test()
    if a.cmd == "put":
        return put(a.store, a.file, a.kind, a.generation)
    if a.cmd == "get":
        return get(a.store, a.hash, a.out)
    if a.cmd == "verify":
        return verify(a.store)
    if a.cmd == "sync":
        return sync(a.store, a.to)
    if a.cmd == "list":
        for e in index_entries(a.store):
            print(json.dumps(e, sort_keys=True))
        return 0
    p.print_help()
    return 2

if __name__ == "__main__":
    sys.exit(main())
