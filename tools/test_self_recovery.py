#!/usr/bin/env python3
"""Deterministic unit/fixture tests only: no real downloads, model inference,
GitHub writes, or fake release artifacts. Any mock verdicts are fixtures."""
import base64
import copy
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile
from unittest.mock import patch

import resume_guard as r
import fetch_model as f
import publish_dataset as p
from ledger import entry_hash

REPO="Lukesworld/aios"
SOURCE="a"*40
HEAD="b"*40
PUBLISHED="c"*40
RUN=12345
MODEL="d"*64
COMBO=r.sha(f"{MODEL}+none".encode())
ROOT=Path(__file__).resolve().parents[1]
BASE=Path(os.environ.get("AIOS_RECOVERY_TEST_REPO",str(ROOT))).resolve()


def reserve_file(path,gen=0):
    entry={"generation":gen,"parent_hash":None,"data_hash":None,"eval":{"verdict":"RESERVED","pending":True},
           "artefact_hash":None,"prev":"GENESIS","ts":1}
    entry["entry_hash"]=entry_hash(entry)
    path.write_bytes((json.dumps(entry,sort_keys=True)+"\n").encode())
    return entry


def artifact(name,member,raw,aid):
    output=io.BytesIO()
    with zipfile.ZipFile(output,"w") as z:z.writestr(member,raw)
    blob=output.getvalue()
    return {"name":name,"id":aid,"expired":False,"digest":"sha256:"+r.sha(blob),"size_in_bytes":len(blob),
            "workflow_run":{"id":RUN,"head_sha":SOURCE}},blob


class RecoveryFixture:
    def __init__(self,path,failed=1,collapsed=True):
        self.ledger=path/"ledger.jsonl"
        reserve_file(self.ledger)
        self.rec=r.make_receipt(self.ledger,repo=REPO,source=SOURCE,head=HEAD,run=RUN,gen=0,seed=0,rows=2,strict=True,model_sha256=MODEL,adapter_sha256="none")
        self.raw=r.wire(self.rec)
        self.repo=f"repos/{REPO}"
        self.run={"id":RUN,"repository":{"full_name":REPO},"head_repository":{"full_name":REPO},
                  "head_branch":"main","path":".github/workflows/evolve.yml","event":"workflow_dispatch",
                  "status":"completed","conclusion":"failure","run_attempt":1,"head_sha":SOURCE}
        def job(name,conclusion):
            return {"name":name,"status":"completed","conclusion":conclusion,"steps":[]}
        self.jobs=[job("reserve","success"),job("assemble","skipped"),job("publish","skipped")]
        self.artifacts=[];self.blobs={}
        self.add("reservation-receipt","receipt.json",self.raw,1)
        self.failed=failed
        for i in r.FLEET+r.CURATE:
            if i==failed:
                j=job(r.shard_name(i),"failure")
                j["steps"]=[{"name":"Run ./.github/actions/model-setup","conclusion":"failure"},
                            {"name":"Publish transient recovery marker","conclusion":"success"}]
                self.jobs.append(j)
                self.marker={"schema":"aios-transient-acquire-v1","run_id":RUN,"attempt":1,"source_commit":SOURCE,
                             "shard":i,"receipt_sha256":r.sha(self.raw),"operation":"fetch-parent-gguf",
                             "errors":[{"curl_exit":28,"http":0},{"curl_exit":22,"http":503}]}
                self.add(r.marker_name(i,1),"transient.json",r.wire(self.marker),100+i)
            elif i in r.CURATE and failed in r.FLEET:
                if collapsed:
                    if i==10:self.jobs.append(job("curate","skipped"))
                else:self.jobs.append(job(r.shard_name(i),"skipped"))
            else:
                self.jobs.append(job(r.shard_name(i),"success"))
                self.add(f"shard-{i}","unused.txt",b"mock successful shard",100+i)
        self.main=HEAD
        self.ci_ok=True
    def add(self,name,member,raw,aid):
        a,b=artifact(name,member,raw,aid)
        self.artifacts.append(a);self.blobs[aid]=b
    def replace_marker(self):
        self.artifacts=[a for a in self.artifacts if a["name"]!=r.marker_name(self.failed,1)]
        self.add(r.marker_name(self.failed,1),"transient.json",r.wire(self.marker),100+self.failed)
    def get(self,path):
        if path==self.repo:return {"fork":False,"default_branch":"main"}
        if path.endswith(f"/actions/runs/{RUN}"):return copy.deepcopy(self.run)
        if path.endswith(f"/actions/runs/{RUN}/attempts/1/jobs?per_page=100"):
            return {"jobs":copy.deepcopy(self.jobs),"total_count":len(self.jobs)}
        if path.endswith(f"/actions/runs/{RUN}/artifacts?per_page=100"):
            return {"artifacts":copy.deepcopy(self.artifacts),"total_count":len(self.artifacts)}
        if path.endswith("/git/ref/heads/main"):return {"ref":"refs/heads/main","object":{"sha":self.main}}
        if path.endswith(f"/compare/{SOURCE}...{HEAD}"):
            return {"status":"ahead","ahead_by":1,"behind_by":0,"base_commit":{"sha":SOURCE},
                    "files":[{"filename":"ledger/ledger.jsonl","status":"modified"}]}
        if path.endswith(f"/contents/ledger/ledger.jsonl?ref={HEAD}"):
            return {"encoding":"base64","content":base64.b64encode(self.ledger.read_bytes()).decode()}
        if "/actions/workflows/ci.yml/runs?" in path:
            return {"total_count":1,"workflow_runs":[{"head_sha":SOURCE,"head_branch":"main","path":".github/workflows/ci.yml",
                "status":"completed","conclusion":"success" if self.ci_ok else "failure","run_number":1}]}
        raise AssertionError("unexpected metadata endpoint "+path)
    def get_bytes(self,path):
        return self.blobs[int(path.split("/")[-2])]
    def plan(self):
        return r.plan(repo=REPO,run_id=RUN,get=self.get,get_bytes=self.get_bytes)


class TestRecovery(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
    def tearDown(self):self.temp.cleanup()
    def fixture(self,**kw):
        return RecoveryFixture(self.root,**kw)
    def test_transient_exact(self):
        for a,b in [(6,0),(7,0),(28,200),(22,503),(22,500),(56,0)]:
            self.assertTrue(r.transient(a,b))
        for a,b in [(22,401),(22,403),(22,429),(22,404),(60,0),(35,0),(0,200),(28,403),(23,200),(22,501)]:
            self.assertFalse(r.transient(a,b))
    def mock_fetch(self,cases,attempt="1"):
        fixture=self.fixture()
        file=self.root/"receipt.json";file.write_bytes(fixture.raw)
        target=self.root/"model.gguf";marker=self.root/"marker.json"
        good=b"GGUFverified"
        seen=[]
        def runner(argv,**kw):
            rc,http,data=cases.pop(0);seen.append((rc,http))
            if data is not None:Path(argv[argv.index("--output")+1]).write_bytes(data)
            return subprocess.CompletedProcess(argv,rc,stdout=f"{http:03}".encode(),stderr=b"")
        with patch.dict(os.environ,GITHUB_RUN_ID=str(RUN),GITHUB_SHA=SOURCE,GITHUB_RUN_ATTEMPT=attempt):
            code=f.fetch("https://huggingface.co/test/model.gguf",target,r.sha(good),file,marker,1,minimum=0,runner=runner,pause=lambda _:None)
        return code,marker,target,seen
    def test_transport_marker_after_two(self):
        code,marker,_,seen=self.mock_fetch([(28,0,None),(22,503,None)])
        self.assertEqual(code,75);self.assertEqual(len(seen),2)
        rec=r.parse(marker.read_bytes())
        self.assertEqual(rec["attempt"],1)
        self.assertEqual(len(rec["errors"]),2)
    def test_second_attempt_no_new_marker(self):
        code,marker,_,seen=self.mock_fetch([(28,0,None),(22,503,None)],attempt="2")
        self.assertEqual(code,75);self.assertFalse(marker.exists())
    def test_transient_then_success(self):
        code,marker,target,seen=self.mock_fetch([(28,0,None),(0,200,b"GGUFverified")])
        self.assertEqual(code,0);self.assertFalse(marker.exists());self.assertEqual(target.read_bytes(),b"GGUFverified")
    def test_auth_no_retry(self):
        code,marker,_,seen=self.mock_fetch([(22,401,None)])
        self.assertEqual(code,1);self.assertFalse(marker.exists());self.assertEqual(len(seen),1)
    def test_bad_hash_no_retry(self):
        code,marker,_,seen=self.mock_fetch([(0,200,b"GGUFwrong")])
        self.assertEqual(code,1);self.assertFalse(marker.exists());self.assertEqual(len(seen),1)
    def test_good_fleet_failed_one(self):
        fixture=self.fixture()
        decision=fixture.plan()
        self.assertEqual(decision["retry_shards"],[1])
        self.assertEqual(len(decision["preserve_shards"]),15)
        self.assertEqual(decision["pending_shards"],[10,11,12,13])
    def test_expanded_skipped_curators(self):
        fixture=self.fixture(collapsed=False)
        self.assertEqual(fixture.plan()["pending_shards"],[10,11,12,13])
    def test_good_curator_failed_one(self):
        fixture=self.fixture(failed=12)
        decision=fixture.plan()
        self.assertEqual(decision["retry_shards"],[12])
        self.assertEqual(len(decision["preserve_shards"]),19)
    def test_no_auth_retry(self):
        fixture=self.fixture()
        fixture.marker["errors"][1]={"curl_exit":22,"http":403};fixture.replace_marker()
        with self.assertRaises(r.Stop):fixture.plan()
    def test_no_timeout_job_retry(self):
        fixture=self.fixture()
        next(j for j in fixture.jobs if j["name"]==r.shard_name(1))["steps"][0]["name"]="Curate real generator rows (verdict per source row)"
        with self.assertRaises(r.Stop):fixture.plan()
    def test_marker_wrong_reservation(self):
        fixture=self.fixture()
        fixture.marker["receipt_sha256"]="0"*64;fixture.replace_marker()
        with self.assertRaises(r.Stop):fixture.plan()
    def test_artifact_exists_on_failed_shard(self):
        fixture=self.fixture()
        fixture.add("shard-1","anything",b"unverifiable partial output",999)
        with self.assertRaises(r.Stop):fixture.plan()
    def test_missing_good_artifact(self):
        fixture=self.fixture()
        fixture.artifacts=[a for a in fixture.artifacts if a["name"]!="shard-0"]
        with self.assertRaises(r.Stop):fixture.plan()
    def test_stale_main_ref(self):
        fixture=self.fixture();fixture.main="f"*40
        with self.assertRaises(r.Stop):fixture.plan()
    def test_ci_failure(self):
        fixture=self.fixture();fixture.ci_ok=False
        with self.assertRaises(r.Stop):fixture.plan()
    def test_no_third_attempt(self):
        fixture=self.fixture();fixture.run["run_attempt"]=2
        with self.assertRaises(r.Stop):fixture.plan()
    def test_wrong_branch_run(self):
        fixture=self.fixture();fixture.run["head_branch"]="repair/gen0-recovery-20261231"
        with self.assertRaises(r.Stop):fixture.plan()
    def test_wrong_workflow(self):
        fixture=self.fixture();fixture.run["path"]=".github/workflows/other.yml"
        with self.assertRaises(r.Stop):fixture.plan()
    def test_wrong_source_ci_ancestor(self):
        fixture=self.fixture()
        def get(path):
            if "/actions/workflows/ci.yml/runs?" in path:return {"total_count":0,"workflow_runs":[]}
            if "/commits/" in path:return {"sha":SOURCE,"parents":[{"sha":"0"*40}],"files":[{"filename":"tools/model.py","status":"modified"}]}
            return fixture.get(path)
        with self.assertRaises(r.Stop):r.trusted_ci(REPO,SOURCE,get)
    def test_corrupt_zip(self):
        fixture=self.fixture();fixture.blobs[101]+=b"tamper"
        with self.assertRaises(r.Stop):fixture.plan()


def write_shard(path,i,rows,receipt):
    f=path/f"shard-{i}.jsonl"
    raw=b"".join(r.wire(x) for x in rows)
    f.write_bytes(raw)
    receipt.update(sha256=r.sha(raw),rows=len(rows))
    Path(str(f)+".provenance.json").write_bytes(r.wire(receipt))


class TestPublication(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.ledger=self.root/"ledger.jsonl"
        reserve_file(self.ledger)
        self.rec=r.make_receipt(self.ledger,repo=REPO,source=SOURCE,head=HEAD,run=RUN,gen=0,seed=0,rows=2,strict=True,model_sha256=MODEL,adapter_sha256="none")
        self.receipt=self.root/"receipt.json";self.receipt.write_bytes(r.wire(self.rec))
        self.incoming=self.root/"incoming";self.incoming.mkdir()
        source=[]
        for i in r.FLEET:
            rows=[{"id":f"{i}-{j}","role":r.ROLES[i],"generation":0,"rung":"model-14b","combo_hash":COMBO,
                  "text":f"mock fixture for {r.ROLES[i]} test item {i}-{j}", "topic":f"topic {i}-{j}"} for j in range(2)]
            write_shard(self.incoming,i,rows,{"seed":i,"role":r.ROLES[i],"generation":0,"combo_hash":COMBO,"counts":{"model-14b":2},"parent_sha256":MODEL,"adapter_sha256":"none"})
            if i<10:source+=rows
        for part in range(4):
            i=part+10
            rows=[{"id":"curate-"+src["id"],"source_id":src["id"],"source_sha256":r.sha(src["text"].encode()),
                   "role":"curate","generation":0,"rung":"model-14b","combo_hash":COMBO,"text":"APPROVE: MOCK fixture",
                   "verdict":"APPROVE","reason":"MOCK fixture","verdict_origin":"model"}
                  for src in source[part::4]]
            write_shard(self.incoming,i,rows,{"seed":i,"role":"curate","generation":0,"combo_hash":COMBO,
                "counts":{"model-14b":len(rows)},"verdicts":{"APPROVE":len(rows),"REJECT":0},
                "input_rows":len(source),"partition":f"{part}/4","adapter_sha256":"none"})
    def tearDown(self):self.temp.cleanup()
    def tamper(self,i,key,val):
        f=self.incoming/f"shard-{i}.jsonl"
        rows=p.jsonl(f);rows[0][key]=val
        receipt=r.parse(Path(str(f)+".provenance.json").read_bytes())
        write_shard(self.incoming,i,rows,receipt)
    def test_valid_dataset(self):
        self.assertEqual(len(p.inspect_shards(self.incoming,self.rec).splitlines()),20)
    def test_duplicate_source_id(self):
        self.tamper(0,"id","1-0")
        with self.assertRaises(r.Stop):p.inspect_shards(self.incoming,self.rec)
    def test_wrong_generation(self):
        self.tamper(0,"generation",1)
        with self.assertRaises(r.Stop):p.inspect_shards(self.incoming,self.rec)
    def test_curator_fallback(self):
        self.tamper(10,"verdict_origin","deterministic-fallback")
        with self.assertRaises(r.Stop):p.inspect_shards(self.incoming,self.rec)
    def test_wrong_source_hash(self):
        self.tamper(10,"source_sha256","0"*64)
        with self.assertRaises(r.Stop):p.inspect_shards(self.incoming,self.rec)
    def test_wrong_combo(self):
        self.tamper(10,"combo_hash","0"*64)
        with self.assertRaises(r.Stop):p.inspect_shards(self.incoming,self.rec)
    def test_bare_git_competing_forward_push_rejected(self):
        # A local bare repository, not any GitHub remote. A competing sibling
        # commit advancing main must reject our ordinary non-force push.
        remote=self.root/"bare.git"
        subprocess.run(["git","init","--bare","--initial-branch=main",str(remote)],check=True,stdout=subprocess.DEVNULL)
        a=self.root/"writer-a";b=self.root/"writer-b"
        def command(cwd,*args,check=True):
            return subprocess.run(["git",*args],cwd=cwd,check=check,capture_output=True,text=True)
        command(self.root,"clone",str(remote),str(a))
        for key,val in (("user.name","fixture"),("user.email","fixture@example.invalid")):command(a,"config",key,val)
        (a/"ledger.jsonl").write_bytes(self.ledger.read_bytes())
        command(a,"add","ledger.jsonl");command(a,"commit","-m","reservation");command(a,"push","origin","main")
        command(self.root,"clone",str(remote),str(b))
        for key,val in (("user.name","fixture"),("user.email","fixture@example.invalid")):command(b,"config",key,val)
        (b/"README").write_text("rival")
        command(b,"add","README");command(b,"commit","-m","rival forward commit");command(b,"push","origin","main")
        rec=dict(self.rec)
        record={"dataset_sha256":"1"*64,"shared_head":"2"*64,"reservation_sha256":"3"*64,"rows":20}
        p.append_cycle(a/"ledger.jsonl",rec,record)
        command(a,"add","ledger.jsonl");command(a,"commit","-m","dataset cycle")
        result=command(a,"push","origin","main",check=False)
        self.assertNotEqual(result.returncode,0)
        self.assertEqual(command(b,"rev-parse","HEAD").stdout.strip(),command(a,"ls-remote","origin","refs/heads/main").stdout.split()[0])
    def test_existing_release_artifact_exact_only(self):
        release=self.root/"release";release.mkdir();(release/"dataset.jsonl").write_bytes(b"fixture data\n")
        meta,blob=artifact("dataset-gen0","dataset.jsonl",b"fixture data\n",333)
        listing=lambda _:{"total_count":1,"artifacts":[meta]}
        self.assertTrue(p.artifact_state(release,"dataset-gen0",REPO,RUN,SOURCE,listing,lambda _:blob))
        (release/"dataset.jsonl").write_bytes(b"changed")
        with self.assertRaises(r.Stop):p.artifact_state(release,"dataset-gen0",REPO,RUN,SOURCE,listing,lambda _:blob)
    def test_actual_assemble_and_idempotent_cycle(self):
        env=dict(os.environ,GEN="0",ROWS="2",PYTHONDONTWRITEBYTECODE="1")
        subprocess.run([sys.executable,str(BASE/"tools/assemble.py")],cwd=self.root,env=env,check=True)
        data=(self.root/"dataset.jsonl").read_bytes()
        (self.root/"dataset.sha256").write_text(r.sha(data)+"  dataset.jsonl\n")
        (self.root/"eval.json").write_bytes(r.wire(p.HOLD))
        for kind in ("dataset.jsonl","dataset.manifest.json","eval.json","next-plan.json","next-proposal.json"):
            subprocess.run([sys.executable,str(BASE/"tools/shared_memory.py"),"put",kind,"--kind",kind,"--generation","0"],
                           cwd=self.root,env=env,check=True,stdout=subprocess.DEVNULL)
        (self.root/"shared-memory-manifest.jsonl").write_bytes((self.root/"shared-memory/index.jsonl").read_bytes())
        assembly=self.root/"assembly";assembly.mkdir()
        for name in p.BASIC|{"shared-memory"}:(self.root/name).rename(assembly/name)
        record=p.prepare(assembly,self.incoming,self.receipt)
        self.assertEqual(record["rows"],20)
        before=self.ledger.read_bytes()
        entry=p.append_cycle(self.ledger,self.rec,record)
        self.assertEqual(entry["eval"]["verdict"],"CYCLE")
        self.assertTrue(entry["eval"]["training_pending"])
        after=self.ledger.read_bytes()
        with self.assertRaises(r.Stop):p.append_cycle(self.ledger,self.rec,record)
        self.assertEqual(self.ledger.read_bytes(),after)
        def state_get(endpoint):
            if endpoint.endswith("/git/ref/heads/main"):return {"object":{"sha":PUBLISHED}}
            if "/compare/" in endpoint:return {"status":"ahead","ahead_by":1,"behind_by":0,"base_commit":{"sha":HEAD},"files":[{"filename":"ledger/ledger.jsonl"}]}
            if "/contents/ledger/" in endpoint:return {"content":base64.b64encode(after).decode()}
            raise AssertionError(endpoint)
        self.assertEqual(p.current_state(self.rec,record,state_get),("ALREADY_PUBLISHED",PUBLISHED))
        wrong=dict(record,dataset_sha256="0"*64)
        with self.assertRaises(r.Stop):p.current_state(self.rec,wrong,state_get)
        self.assertTrue(after.startswith(before))
        # Verify the official assembly ZIP reconstruction, then reject tampering.
        stream=io.BytesIO()
        with zipfile.ZipFile(stream,"w") as z:
            for member in assembly.rglob("*"):
                if member.is_file():z.write(member,member.relative_to(assembly))
        blob=stream.getvalue()
        a={"name":"assembly-candidate","id":88,"expired":False,"size_in_bytes":len(blob),"digest":"sha256:"+r.sha(blob),
           "workflow_run":{"id":RUN,"head_sha":SOURCE}}
        result=p.official_assembly(assembly,self.rec,self.receipt,lambda _:{"total_count":1,"artifacts":[a]},lambda _:blob)
        self.assertEqual(record,result)
        (assembly/"dataset.jsonl").write_bytes(b"corrupt")
        with self.assertRaises(r.Stop):p.official_assembly(assembly,self.rec,self.receipt,lambda _:{"total_count":1,"artifacts":[a]},lambda _:blob)

if __name__=="__main__":unittest.main(verbosity=2)
