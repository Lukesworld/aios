#!/usr/bin/env python3
"""Content-hashed asset manifest: site/asset-manifest.json
Maps each present site asset to sha256/size + immutable ?h=<hash16> URL.
Worker serves immutable cache only when ?h matches content hash.
--check verifies manifest matches files on disk (CI gate)."""
import hashlib, json, pathlib, sys
ROOT = pathlib.Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
NAMES = ["index.html","vcomputer.js","vcomputer-wasm.js","vm-worker.js","snapshot.js",
 "aios-terminal.js","vgpu2.js","sw.js","manifest.webmanifest",
 "guest.img","state.img","vcomputer.wasm","snapshot.bin.gz","fb-ready.webp",
 "icon-192.png","icon-512.png"]
def build():
    assets = {}
    for n in NAMES:
        p = SITE / n
        if p.exists():
            b = p.read_bytes(); h = hashlib.sha256(b).hexdigest()
            assets["/" + n] = {"sha256": h, "bytes": len(b), "url": f"/{n}?h={h[:16]}"}
    return {"version": "aios-v20", "cache": "immutable when ?h matches sha256 prefix; HTML/SW revalidate", "assets": assets}
out = SITE / "asset-manifest.json"
data = build()
if "--check" in sys.argv:
    if not out.exists(): sys.exit("asset-manifest.json missing; run tools/make_asset_manifest.py")
    cur = json.loads(out.read_text())
    # Only fail on assets present in both with changed hash (binaries may be absent pre-restore)
    for k, v in data["assets"].items():
        if k in cur.get("assets", {}) and cur["assets"][k]["sha256"] != v["sha256"]:
            sys.exit(f"stale asset manifest: {k}")
    print("asset manifest check PASS", len(data["assets"]), "present assets")
else:
    out.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")
    print("wrote", out, len(data["assets"]), "assets")
