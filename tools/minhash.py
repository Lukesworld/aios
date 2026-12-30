#!/usr/bin/env python3
"""MinHash LSH near-duplicate detection for dataset curation.

Exact-hash dedupe (assemble) misses paraphrase/near-dup rows that
cause self-training collapse. MinHash over word 3-shingles estimates
Jaccard similarity; LSH bands bucket candidates in O(n) instead of
O(n^2) pairwise. Pure stdlib, deterministic seeds.
"""
import hashlib, json, re, sys

PRIME = (1 << 61) - 1

def shingles(text, k=3):
    w = re.findall(r"\w+", text.lower())
    return {" ".join(w[i:i+k]) for i in range(max(1, len(w)-k+1))} if w else set()

def signature(text, num_perm=64):
    sh = shingles(text)
    if not sh:
        return tuple([PRIME] * num_perm)
    hashes = [int(hashlib.sha256(s.encode()).hexdigest()[:16], 16) for s in sh]
    sig = []
    for i in range(num_perm):
        a, b = 2*i+1, 1000003*i+17  # deterministic universal hash family
        sig.append(min((a*h + b) % PRIME for h in hashes))
    return tuple(sig)

def jaccard(sig_a, sig_b):
    return sum(1 for a, b in zip(sig_a, sig_b) if a == b) / len(sig_a)

def near_duplicates(rows, threshold=0.8, bands=16):
    """Return set of row indexes that are near-dups of an earlier row."""
    sigs = [signature(r.get("text", "")) for r in rows]
    rows_per_band = len(sigs[0]) // bands if sigs else 0
    buckets, dup = {}, set()
    for idx, sig in enumerate(sigs):
        candidates = set()
        for b in range(bands):
            key = (b, sig[b*rows_per_band:(b+1)*rows_per_band])
            candidates.update(buckets.get(key, []))
            buckets.setdefault(key, []).append(idx)
        if any(jaccard(sig, sigs[c]) >= threshold for c in candidates):
            dup.add(idx)
    return dup

def self_test():
    rows = [{"text": "the fleet generates training rows for the model"},
            {"text": "the fleet generates training rows for the model today"},
            {"text": "quantum bananas orbit silently beyond mars"}]
    dup = near_duplicates(rows, threshold=0.5)
    assert dup == {1}, dup
    assert jaccard(signature(rows[0]["text"]), signature(rows[0]["text"])) == 1.0
    print("minhash self-test PASS")
    return 0

if __name__ == "__main__":
    sys.exit(self_test() if "--self-test" in sys.argv else
             print(json.dumps(sorted(near_duplicates(
                 [json.loads(l) for l in sys.stdin if l.strip()])))) or 0)
