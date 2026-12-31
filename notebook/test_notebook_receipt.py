"""Exercise the complete actual receipt-producing training cell, with fake trainer.
Only output path is redirected; no installed ML libraries or network needed.
"""
import json,os,sys,time,types,hashlib,tempfile
from pathlib import Path
from unittest.mock import patch
import runpy
root=Path(__file__).resolve().parents[1]
n=json.loads((root/'notebook/colab-complete.ipynb').read_text())
for i,c in enumerate(n['cells']):
    if c['cell_type']=='code': compile(''.join(c['source']),f'cell{i}','exec')
checkout=root
source_commit='b'*40
class Model:
    config=types.SimpleNamespace(use_cache=True)
    def print_trainable_parameters(self): pass
class Tok:
    eos_token='<EOS>'
    def save_pretrained(self,path): pass
class Trainer:
    def __init__(self,**kw): self.state=types.SimpleNamespace(global_step=5)
    def train(self): return types.SimpleNamespace(global_step=5,training_loss=.125,metrics={'train_loss':.125})
    def save_model(self,path):
        p=Path(path);p.mkdir(parents=True)
        (p/'adapter_model.safetensors').write_bytes(b'fixture')
        (p/'adapter_config.json').write_text('{}')
class BadTrainer(Trainer):
    def train(self):raise RuntimeError('fake training failure')
class MissingTrainer(Trainer):
    def save_model(self,path):Path(path).mkdir(parents=True)
for class_,passed in [(Trainer,True),(BadTrainer,False),(MissingTrainer,False)]:
    with tempfile.TemporaryDirectory() as tmp:
        code=''.join(n['cells'][8]['source']).replace('/content/gen0-ckpt',str(Path(tmp)/'gen0-ckpt'))
        mods={
            'peft':types.SimpleNamespace(LoraConfig=lambda **kw:None,get_peft_model=lambda m,l:m,prepare_model_for_kbit_training=lambda m,**kw:m),
            'datasets':types.SimpleNamespace(Dataset=types.SimpleNamespace(from_list=lambda x:x)),
            'trl':types.SimpleNamespace(SFTTrainer=class_,SFTConfig=lambda **kw:kw)}
        scope=dict(ready=True,Path=Path,hashlib=hashlib,json=json,os=os,runpy=runpy,time=time,
            DRIVE_OK=False,model=Model(),tok=Tok(),rows=[dict(prompt='Add',completion='a+b')],
            dataset_source='fleet-dataset',source_dataset_hash='d'*64,dataset_hash='a'*64,
            generation_id=11,repo=checkout,source_commit=source_commit,
            provenance={'rung':'14B-NF4'},checked_checkout=lambda r:source_commit)
        with patch.dict(sys.modules,mods),patch.dict(os.environ,{'AIOS_TRAINING_RUN_ID':'c'*32}):
            try:exec(code,scope)
            except (RuntimeError,ValueError):
                if passed: raise
            else:
                assert passed
        files=list(Path(tmp).rglob('training-return.json'))
        assert bool(files)==passed
        if passed:
            rec=json.loads(files[0].read_text())
            assert rec['steps']==5 and rec['training_loss']==.125 and rec['verdict']=='HOLD_PARENT'
            assert rec['generation']==11 and rec['source_commit']==source_commit and rec['dataset_sha256']=='a'*64
            assert scope['ready']
        else: assert not scope['ready']
print('PASS full cell8 receipt placement: fake training success + training failure + missing adapter; NOT actual ML training')
