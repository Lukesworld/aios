#!/usr/bin/env python3
"""Restore exact AIOS VM/site binaries from base64 parts in binaries/."""
import base64,hashlib,json,pathlib,sys
root=pathlib.Path(__file__).resolve().parent.parent
man=json.loads((root/"binaries/MANIFEST.json").read_text())
for e in man["files"]:
 data=base64.b64decode("".join((root/p).read_text().strip() for p in e["b64_parts"]))
 assert len(data)==e["size"],(e["path"],len(data))
 assert hashlib.sha256(data).hexdigest()==e["sha256"],e["path"]
 out=root/e["path"]; out.parent.mkdir(parents=True,exist_ok=True); out.write_bytes(data)
 print("OK",e["path"],len(data),e["sha256"][:16])
