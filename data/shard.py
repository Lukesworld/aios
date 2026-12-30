#!/usr/bin/env python3
"""Deterministic dataset shard generator: same seed -> same shard, hash-verifiable."""
import argparse, hashlib, json, random
TEMPLATES = [
 "The {a} allocates {b} and reports {c}.",
 "Receipt before claim: {a} verifies {b} against {c}.",
 "Generation {n}: parent {a} trains child on {b}, judged by {c}.",
]
A=["fleet","coordinator","runner","ledger","notebook","swarm"]
B=["the shard","the dataset","the checkpoint","the eval","the weights"]
C=["the ledger","the held-out set","the hash","the receipt","the parent"]
def main():
    p=argparse.ArgumentParser(); p.add_argument("--seed",type=int,required=True)
    p.add_argument("--count",type=int,default=200); p.add_argument("--out",required=True)
    a=p.parse_args(); r=random.Random(a.seed); rows=[]
    for i in range(a.count):
        t=r.choice(TEMPLATES).format(a=r.choice(A),b=r.choice(B),c=r.choice(C),n=r.randint(0,99))
        rows.append({"id":f"{a.seed}-{i}","text":t})
    blob="\n".join(json.dumps(x,sort_keys=True) for x in rows)+"\n"
    open(a.out,"w").write(blob)
    print(json.dumps({"seed":a.seed,"rows":len(rows),"sha256":hashlib.sha256(blob.encode()).hexdigest()}))
if __name__=="__main__": main()
