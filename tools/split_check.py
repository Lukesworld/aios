"""Round-trip a GGUF through one disposable part at a time."""
import hashlib
import sys
import tempfile

source=hashlib.sha256()
joined=hashlib.sha256()
with open(sys.argv[1],'rb') as f, open('quantize-parts.sha256','w') as manifest:
    index=0
    while first:=f.read(1<<20):
        part=hashlib.sha256()
        with tempfile.TemporaryFile() as tmp:
            chunk=first
            for i in range(1800):
                if i:
                    chunk=f.read(1<<20)
                if not chunk:
                    break
                source.update(chunk)
                part.update(chunk)
                tmp.write(chunk)
            tmp.seek(0)
            check=hashlib.sha256()
            while chunk:=tmp.read(1<<20):
                check.update(chunk)
                joined.update(chunk)
            if check.digest()!=part.digest():
                raise ValueError('part mismatch')
            print(part.hexdigest(),f' part-{index}',file=manifest)
            index+=1
if not index or joined.digest()!=source.digest():
    raise ValueError('round trip failed')
print(source.hexdigest())
