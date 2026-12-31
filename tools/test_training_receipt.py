import json,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
from training_receipt import create_receipt,verify_receipt

class Test(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.p=Path(self.tmp.name)
        self.a=self.p/'adapter';self.a.mkdir()
        self.r=self.p/'training-return.json'
        (self.a/'adapter_config.json').write_text('{}')
        (self.a/'adapter_model.safetensors').write_bytes(b'fixture, not weights')
        self.ctx=dict(generation=11,dataset_sha256='a'*64,source_commit='b'*40,run_id='c'*32,dataset_source='fleet-dataset',source_dataset_sha256='d'*64,model='Qwen/Qwen2.5-Coder-14B-Instruct',rung='14B-NF4')
    def tearDown(self): self.tmp.cleanup()
    def make(self): return create_receipt(self.ctx,5,0.125,self.a,self.r)
    def verify(self,ctx=None): return verify_receipt(self.r,self.a,ctx or self.ctx)
    def mutate(self,key,val):
        r=json.loads(self.r.read_text());r[key]=val;self.r.write_text(json.dumps(r))
    def test_positive(self):
        self.assertEqual(self.make(),self.verify())
    def test_missing_receipt(self):
        with self.assertRaises(ValueError):self.verify()
    def test_missing_weights(self):
        (self.a/'adapter_model.safetensors').unlink()
        with self.assertRaises(ValueError):self.make()
    def test_invalid_telemetry(self):
        for step,loss in [(0,1),(True,1),(1,float('nan')),(1,-1),(1,None)]:
            with self.subTest(step=step,loss=loss),self.assertRaises(ValueError):create_receipt(self.ctx,step,loss,self.a,self.r)
    def test_stale_context(self):
        self.make()
        for field,val in [('run_id','f'*32),('generation',10),('source_commit','a'*40),('dataset_sha256','e'*64),('source_dataset_sha256','f'*64)]:
            with self.subTest(field=field),self.assertRaises(ValueError): self.verify(dict(self.ctx,**{field:val}))
    def test_tampered_weights(self):
        self.make(); (self.a/'adapter_model.safetensors').write_bytes(b'tampered')
        with self.assertRaises(ValueError): self.verify()
    def test_changed_verdict(self):
        self.make();self.mutate('verdict','PROMOTE')
        with self.assertRaises(ValueError): self.verify()
    def test_unknown_fields(self):
        self.make();self.mutate('extra',1)
        with self.assertRaises(ValueError): self.verify()
    def test_no_overwrite(self):
        self.make()
        with self.assertRaises(FileExistsError): self.make()
    def test_seed_not_fleet(self):
        seed=dict(self.ctx,generation=0,dataset_source='seed-fallback',source_dataset_sha256=None)
        create_receipt(seed,1,0.5,self.a,self.r)
        with self.assertRaises(ValueError): self.verify()
    def test_duplicate_key(self):
        self.make();self.r.write_text(self.r.read_text().replace('"steps": 5','"steps": 5, "steps": 5'))
        with self.assertRaises(ValueError): self.verify()
    def test_linked_weights(self):
        file=self.a/'adapter_model.safetensors';file.unlink();file.symlink_to(self.a/'adapter_config.json')
        with self.assertRaises(ValueError):self.make()
if __name__=='__main__': unittest.main(verbosity=2)
