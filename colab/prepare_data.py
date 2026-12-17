#!/usr/bin/env python3
"""Build open-corpus training text. No personal data.
Sources (streamed via HuggingFace datasets, check each licence before release):
  TinyStories (roneneldan/TinyStories) - simple coherent English, ~2GB
  WikiText-103 (wikitext/wikitext-103-raw-v1) - CC BY-SA, ~500MB
  Dolma / RedPajama subsets - ODC-BY / Apache-2.0 mixes, stream a slice
Colab: pip install datasets; python prepare_data.py --mb 600 --out data.txt
Byte-level model: 1 byte = 1 token, so --mb 600 ~= 600M tokens.
"""
import argparse, hashlib, json
ap = argparse.ArgumentParser(); ap.add_argument("--mb", type=int, default=600)
ap.add_argument("--out", default="data.txt"); a = ap.parse_args()
from datasets import load_dataset
budget, written, seen, manifest = a.mb * 1_000_000, 0, set(), []
sources = [("roneneldan/TinyStories", None, "text", 0.5),
           ("Salesforce/wikitext", "wikitext-103-raw-v1", "text", 0.3),
           ("allenai/dolma", None, "text", 0.2)]
with open(a.out, "wb") as f:
    for name, cfg, field, frac in sources:
        cap = int(budget * frac); got = 0
        try:
            ds = load_dataset(name, cfg, split="train", streaming=True)
            for row in ds:
                t = (row.get(field) or "").strip()
                if len(t) < 200: continue
                h = hashlib.blake2b(t.encode("utf-8","ignore"), digest_size=8).digest()
                if h in seen: continue
                seen.add(h)
                b = t.encode("utf-8", "ignore") + b"\n\n"
                f.write(b); got += len(b); written += len(b)
                if got >= cap: break
        except Exception as e:
            print(f"skip {name}: {e}")
        print(name, f"{got/1e6:.0f}MB")
        manifest.append({"source": name, "mb": round(got/1e6,1)})
print(f"total {written/1e6:.0f}MB -> {a.out} unique_docs={len(seen)}")
json.dump({"total_mb": round(written/1e6,1), "unique_docs": len(seen), "sources": manifest},
          open(a.out + ".manifest.json", "w"), indent=1)
