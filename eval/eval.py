#!/usr/bin/env python3
"""Execution-based frozen held-out eval gate.
Scores candidate code by RUNNING it against frozen tests, never by a
self-reported 'correct' boolean (design-lane3 finding 4). Candidates are
JSONL rows {"id": heldout_id, "code": python_source}. Each runs in a
subprocess: hard timeout, no stdin, CPU/memory/filesize rlimits, minimal
env, isolated mode. Temp file deleted on consumption. PROMOTE requires
child >= parent+margin AND zero regressions.
"""
import ast
import argparse, json, os, re, resource, subprocess, sys, tempfile

def load_jsonl(path): return [json.loads(l) for l in open(path) if l.strip()]
def extract_code(text):
    m=re.search(r"```(?:python)?\s*\n(.*?)```", text or "", re.S)
    return (m.group(1) if m else (text or "")).strip()
def _limits():
    resource.setrlimit(resource.RLIMIT_CPU,(10,10))
    resource.setrlimit(resource.RLIMIT_AS,(1024**3,1024**3))
    resource.setrlimit(resource.RLIMIT_FSIZE,(10**7,10**7))
def run_candidate(code,tests,timeout=10):
    # Restricted subset for the frozen pure-function suite. Tests are trusted.
    if len(code)>16384: return False,"oversize"
    try:
        tree=ast.parse(code)
        for node in ast.walk(tree):
            if isinstance(node,(ast.ImportFrom,ast.ClassDef,ast.Global,ast.Nonlocal,
                                ast.With,ast.Try,ast.AsyncFunctionDef,ast.Lambda)):
                return False,"unsupported syntax"
            if isinstance(node,ast.Import) and ast.unparse(node)!="import hashlib":
                return False,"import"
            if isinstance(node,ast.Attribute) and node.attr not in (
                    "join","lower","upper","strip","split","replace","startswith","endswith","isalnum","isalpha","isdigit","encode","sha256","hexdigest","append","pop","insert","get","keys","values","items","count","index"):
                return False,"attribute"
            if isinstance(node,ast.Name) and node.id.startswith("_") and node.id!="_":
                return False,"private"
            if isinstance(node,ast.FunctionDef) and (node.decorator_list or node.name.startswith("_")):
                return False,"definition"
        if sum(isinstance(n,ast.FunctionDef) for n in tree.body)!=1 or any(
                not isinstance(n,(ast.Import,ast.FunctionDef)) for n in tree.body):
            return False,"expected one function"
    except (ValueError,SyntaxError,RecursionError):
        return False,"syntax"
    harness="""import hashlib
safe={k:vars(__import__('builtins'))[k] for k in
      'range int str bool float list tuple set dict sum len all any min max abs enumerate reversed zip sorted'.split()}
scope={'__builtins__':safe,'hashlib':hashlib}
exec(%r,scope)
exec(%r, {**globals(),%r:scope[%r]})
"""
    name=next(n.name for n in tree.body if isinstance(n,ast.FunctionDef))
    source=ast.unparse(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef)],type_ignores=[]))
    try:
        with tempfile.TemporaryDirectory() as cwd:
            r=subprocess.run([sys.executable,"-IS","-c",harness%(source,tests,name,name)],
                cwd=cwd,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                timeout=timeout,stdin=subprocess.DEVNULL,env={},preexec_fn=_limits)
        return (True,"pass") if r.returncode==0 else (False,"failed")
    except subprocess.TimeoutExpired: return False,"timeout"
def score(candidates,heldout):
    by_id={r["id"]:extract_code(r.get("code") or r.get("completion") or "") for r in candidates}
    if len(by_id)!=len(candidates) or set(by_id)!={t["id"] for t in heldout}: raise ValueError("candidate IDs")
    results={}
    for t in heldout:
        code=by_id.get(t["id"],"")
        if not code: results[t["id"]]={"pass":False,"detail":"missing candidate"}
        else:
            ok,d=run_candidate(code,t["tests"]); results[t["id"]]={"pass":ok,"detail":d}
    return sum(1 for v in results.values() if v["pass"])/max(len(heldout),1),results
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--heldout",default=os.path.join(os.path.dirname(os.path.abspath(__file__)),"heldout.jsonl"))
    p.add_argument("--parent",required=True); p.add_argument("--child",required=True)
    p.add_argument("--margin",type=float,default=0.01); a=p.parse_args()
    heldout=load_jsonl(a.heldout)
    if not heldout or len({t["id"] for t in heldout})!=len(heldout) or not 0<a.margin<=1: p.error("invalid suite or margin")
    ps,pres=score(load_jsonl(a.parent),heldout); cs,cres=score(load_jsonl(a.child),heldout)
    regressions=[t for t in pres if pres[t]["pass"] and not cres[t]["pass"]]
    verdict="PROMOTE" if (cs>=ps+a.margin and not regressions) else "HOLD_PARENT"
    tiers={}
    for t in heldout:
        tier=t.get("tier","untiered"); d=tiers.setdefault(tier,{"tasks":0,"parent_pass":0,"child_pass":0})
        d["tasks"]+=1; d["parent_pass"]+=bool(pres[t["id"]]["pass"]); d["child_pass"]+=bool(cres[t["id"]]["pass"])
    print(json.dumps({"eval_version":"tiered-v2-20","parent":ps,"child":cs,"margin":a.margin,"tasks":len(heldout),
                      "tiers":tiers,"regressions":regressions,"child_results":cres,"verdict":verdict},indent=1))
    return 0 if verdict=="PROMOTE" else 1
if __name__=="__main__": sys.exit(main())
