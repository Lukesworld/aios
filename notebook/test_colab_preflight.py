import os
import hashlib,json,tempfile
from pathlib import Path
n=json.loads(Path(__file__).with_name('colab-complete.ipynb').read_text())
for i,c in enumerate(n['cells']):
    if c['cell_type']=='code': compile(''.join(c['source']),f'cell {i}','exec')
s=''.join(n['cells'][1]['source'])
env={}
exec(s.split("if os.environ.get('AIOS_SUPERVISED_RUN')",1)[0],env)
env['checked_checkout'](Path(os.environ['AIOS_TEST_CHECKOUT']).resolve())
with tempfile.TemporaryDirectory() as tmp:
    p=Path(tmp)/'rows'; q=Path(tmp)/'sum'
    raw=b'{"role":"generate","rung":"model-14b","topic":"Add","text":"a+b"}\n'
    digest=hashlib.sha256(raw).hexdigest()
    good=[{'data_hash':digest,'generation':11,'eval':{'verdict':'CYCLE'}}]
    p.write_bytes(raw); q.write_text(digest)
    load=env['load_fleet']
    assert load(p,q,good)==([dict(prompt='Add',completion='a+b')],digest,11)
    def rejects(log):
        try: load(p,q,log)
        except (ValueError,OSError): return
        raise AssertionError('accepted invalid fixture')
    rejects([]); rejects([dict(good[0],generation=True)])
    q.write_text(''); rejects(good)
    q.write_text(digest); p.write_bytes(raw+b' '); rejects(good)
    q.unlink(); rejects(good)
    env.update(provenance={}, model=object(), plan=True)
    exec(''.join(n['cells'][6]['source']),env)
    assert env['ready'] and env['generation_id']==0 and len(env['rows'])==20
try: exec(s,{'__builtins__':__builtins__})
except RuntimeError as e: assert 'AIOS_SUPERVISED_RUN' in str(e)
else: raise AssertionError('not supervised')
print('PASS: code compile; reviewed checkout; verified data; five negative cases; seed generation; no-start guard')

# Full-cell integration with only runtime IO adapters mocked; no GPU or network.
import builtins,os,runpy,types,sys
from unittest.mock import patch
cell6=''.join(n['cells'][6]['source'])
checkout=Path(os.environ['AIOS_TEST_CHECKOUT']).resolve()
loader=runpy.run_path(str(checkout/'tools/ledger.py'))
real_import=builtins.__import__
with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp)
    raw=b'{"role":"generate","rung":"model-14b","topic":"Add","text":"a+b"}\n'
    digest=hashlib.sha256(raw).hexdigest()
    receipt={'data_hash':digest,'generation':11,'eval':{'verdict':'CYCLE'},'prev':'GENESIS','ts':1}
    receipt['entry_hash']=loader['entry_hash'](receipt)
    ledger=root/'ledger.jsonl'
    ledger.write_text(json.dumps(receipt)+'\n')
    def mapped(p,*args):
        if p=='/content/aios': return checkout
        if isinstance(p,str) and p.startswith('/content/'): return root/p.removeprefix('/content/')
        return Path(p,*args)
    def imp(name,*args,**kwargs):
        if name=='pathlib': return types.SimpleNamespace(Path=mapped)
        if name=='torch': return types.SimpleNamespace(cuda=types.SimpleNamespace(is_available=lambda:False))
        return real_import(name,*args,**kwargs)
    def mockrun(path,**kwargs):
        assert Path(path)==checkout/'tools/ledger.py'
        return {'load': lambda p:loader['load'](ledger)}
    def full(flags):
        state={}
        with patch.dict(os.environ,flags,clear=True),patch('builtins.__import__',side_effect=imp),patch('runpy.run_path',side_effect=mockrun):
            exec(s,state)
            state.update(model=object(),plan=True)
            exec(cell6,state)
            exec(cell6,state) # idempotent staging, including provenance
        return state
    (root/'dataset.jsonl').write_bytes(raw)
    (root/'dataset.sha256').write_text(digest)
    state=full({'AIOS_SUPERVISED_RUN':'1'})
    assert state['rows']==[dict(prompt='Add',completion='a+b')],state['rows']
    assert state['generation_id']==11 and state['ready']
    assert state['provenance']['dataset_source']=='fleet-dataset'
    assert state['provenance']['source_dataset_sha256']==digest
    (root/'dataset.sha256').write_text('wrong')
    try: full({'AIOS_SUPERVISED_RUN':'1','AIOS_ALLOW_SEED':'1'})
    except ValueError as e: assert 'checksum' in str(e)
    else: raise AssertionError('seed fallback accepted bad supplied data')
    (root/'dataset.jsonl').unlink()
    (root/'dataset.sha256').unlink()
    state=full({'AIOS_SUPERVISED_RUN':'1','AIOS_ALLOW_SEED':'1'})
    assert state['ready'] and state['generation_id']==0 and len(state['rows'])==20
    assert state['provenance']['source_dataset_sha256'] is None
    assert state['provenance']['dataset_source']=='seed-fallback'
print('PASS full notebook cell 1+6: verified fleet state retained, repeated cell6 stable, bad supplied dataset rejects even with seed enabled, explicit seed retains generation 0')
