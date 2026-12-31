import copy, importlib.util, json, os, pathlib, shutil, subprocess, sys, tempfile, unittest
sys.path.insert(0, os.path.abspath('tools'))
import recover_gen0 as r
BASE=pathlib.Path(os.environ.get('AIOS_RECOVERY_RAW','raw-source')).resolve()
REPO=pathlib.Path(os.environ.get('AIOS_RECOVERY_REPO',str(pathlib.Path(__file__).resolve().parents[1]))).resolve()
class Test(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=pathlib.Path(self.temp.name)
        self.raw=self.root/'raw'; self.raw.mkdir()
        for i in r.PINNED: shutil.copyfile(BASE/f'shard-{i}.zip',self.raw/f'shard-{i}.zip')
        self.inc=self.root/'incoming'
        self.report=self.root/'source.json'
        self.verdicts=self.root/'verdicts'; self.verdicts.mkdir()
    def tearDown(self): self.temp.cleanup()
    def prepare(self):
        return r.prepare(self.raw,self.inc,self.report)
    def mock(self):
        self.prepare()
        source=[x for p in sorted(self.inc.glob('shard-*.jsonl')) for x in r.jsonl(p.read_bytes()) if x['role']=='generate']
        for k in range(4):
            i=k+10; rows=[]
            for src in source[k::4]:
                rows.append(dict(id='curate-'+src['id'],source_id=src['id'],source_sha256=r.sha(src['text'].encode()),generation=0,combo_hash=r.COMBO,rung='model-14b',role='curate',verdict='APPROVE',verdict_origin='model',reason='MOCK FIXTURE ONLY',text='APPROVE: MOCK FIXTURE ONLY'))
            f=self.verdicts/f'shard-{i}.jsonl'
            p=bytes().join(r.wire(x) for x in rows);f.write_bytes(p)
            rec=dict(sha256=r.sha(p),generation=0,role='curate',seed=i,rows=15,input_rows=60,partition=f'{k}/4',combo_hash=r.COMBO,adapter_sha256='none',counts={'model-14b':15},verdicts={'APPROVE':15,'REJECT':0})
            pathlib.Path(str(f)+'.provenance.json').write_bytes(r.wire(rec))
    def change(self,k,v):
        f=self.verdicts/'shard-10.jsonl';rows=r.jsonl(f.read_bytes());rows[0][k]=v
        p=bytes().join(r.wire(x) for x in rows);f.write_bytes(p)
        receipt=pathlib.Path(str(f)+'.provenance.json'); rec=json.loads(receipt.read_bytes());rec['sha256']=r.sha(p);receipt.write_bytes(r.wire(rec))
    def reject(self):
        with self.assertRaises(ValueError):r.verify_curators(self.inc,self.verdicts,self.root/'verdict.json')
    def test_real_archives_normalize(self):
        m=self.prepare()
        self.assertEqual(len(m['rows']),60)
        cleaned=r.jsonl((self.inc/'shard-0.jsonl').read_bytes())
        self.assertFalse(any('Loading model...' in x['text'] for x in cleaned))
        self.assertTrue(all(len(x['raw_text_sha256']) == len(x['clean_text_sha256']) == 64 and x['raw_text_sha256'] != x['clean_text_sha256'] for x in m['rows']))
    def test_raw_mutated(self):
        f=self.raw/'shard-2.zip';f.write_bytes(f.read_bytes()+b'tamper')
        with self.assertRaises(ValueError):self.prepare()
    def test_source_missing(self):
        (self.raw/'shard-3.zip').unlink()
        with self.assertRaises(ValueError):self.prepare()
    def test_stale_reservation(self):
        p=self.root/'ledger';p.write_bytes((REPO/'ledger/ledger.jsonl').read_bytes().replace(b'RESERVED',b'CYCLE'))
        with self.assertRaises(ValueError):r.reservation(p)
    def test_fake_source_hash(self):
        self.mock();self.change('source_sha256','0'*64);self.reject()
    def test_false_fallback_approval(self):
        self.mock();self.change('verdict_origin','deterministic-fallback');self.reject()
    def test_false_veto_approval(self):
        self.mock();self.change('verdict_origin','model+policy-veto');self.reject()
    def test_wrong_combo(self):
        self.mock();self.change('combo_hash','0'*64);self.reject()
    def test_curator_partition_wrong(self):
        self.mock();self.change('source_id','9-4');self.reject()
    def test_full_mocked_path(self):
        self.mock()
        s=r.verify_curators(self.inc,self.verdicts,self.root/'verdict.json');self.assertEqual(s['verified_model_verdicts'],60)
        env=dict(os.environ,GEN='0',ROWS='6',PYTHONDONTWRITEBYTECODE='1')
        subprocess.run([sys.executable,str(REPO/'tools/assemble.py')],cwd=self.root,env=env,check=True)
        rows=r.jsonl((self.root/'dataset.jsonl').read_bytes())
        self.assertTrue(0<len(rows)<=60)
        self.assertTrue(all(x['rung']=='model-14b' and 'Loading model...' not in x['text'] for x in rows))
        print('Mocked curator integration only, real archive inputs:',len(rows),'deduped rows')
unittest.main(verbosity=2)
