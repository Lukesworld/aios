#!/usr/bin/env python3
"""Tiny byte-level transformer, trained from scratch with numpy only.
Manual forward/backward (no autograd framework), Adam, deterministic seed.
Exports float32 weights (AIW1) and int8-quantised weights (AIQ1) in the
binary format read by src/ai_core.c. Checkpoint written early and often.
"""
import argparse, json, math, os, struct, time
import numpy as np

CFG = dict(vocab=128, ctx=64, d=64, layers=2, heads=4, ffn=128)
HERE = os.path.dirname(os.path.abspath(__file__))

def init_params(cfg, rng):
    V,T,D,L,F = cfg['vocab'],cfg['ctx'],cfg['d'],cfg['layers'],cfg['ffn']
    def w(*s, scale=None):
        return (rng.standard_normal(s) * (scale or math.sqrt(2.0/s[0]))).astype(np.float32)
    p = {}
    p['tok'] = w(V,D,scale=0.05); p['pos'] = w(T,D,scale=0.02)
    for i in range(L):
        p[f'l{i}.ln1w']=np.ones(D,np.float32); p[f'l{i}.ln1b']=np.zeros(D,np.float32)
        p[f'l{i}.qkv']=w(D,3*D); p[f'l{i}.qkbb']=np.zeros(3*D,np.float32)
        p[f'l{i}.proj']=w(D,D); p[f'l{i}.projb']=np.zeros(D,np.float32)
        p[f'l{i}.ln2w']=np.ones(D,np.float32); p[f'l{i}.ln2b']=np.zeros(D,np.float32)
        p[f'l{i}.mlp']=w(D,F); p[f'l{i}.mlpb']=np.zeros(F,np.float32)
        p[f'l{i}.mlp2']=w(F,D); p[f'l{i}.mlp2b']=np.zeros(D,np.float32)
    p['lnw']=np.ones(D,np.float32); p['lnb']=np.zeros(D,np.float32)
    p['head']=w(D,V,scale=0.02); p['headb']=np.zeros(V,np.float32)
    return p

def tensor_order(cfg):
    names=['tok','pos']
    for i in range(cfg['layers']):
        names += [f'l{i}.ln1w',f'l{i}.ln1b',f'l{i}.qkv',f'l{i}.qkbb',f'l{i}.proj',
                  f'l{i}.projb',f'l{i}.ln2w',f'l{i}.ln2b',f'l{i}.mlp',f'l{i}.mlpb',
                  f'l{i}.mlp2',f'l{i}.mlp2b']
    names += ['lnw','lnb','head','headb']
    return names

def ln_fwd(x,w,b):
    mu=x.mean(-1,keepdims=True); xc=x-mu; var=(xc*xc).mean(-1,keepdims=True)
    inv=1.0/np.sqrt(var+1e-5); xh=xc*inv; return xh*w+b,(xh,inv,w)
def ln_bwd(dy,cache):
    xh,inv,w=cache; D=dy.shape[-1]
    dw=(dy*xh).reshape(-1,D).sum(0); db=dy.reshape(-1,D).sum(0)
    dxh=dy*w
    dx=inv/D*(D*dxh-dxh.sum(-1,keepdims=True)-xh*(dxh*xh).sum(-1,keepdims=True))
    return dx.astype(np.float32),dw.astype(np.float32),db.astype(np.float32)

def forward(p,cfg,idx,targets=None):
    B,T=idx.shape; D,H,L=cfg['d'],cfg['heads'],cfg['layers']; hd=D//H
    x=p['tok'][idx]+p['pos'][:T][None]
    caches=[]
    mask=np.triu(np.ones((T,T),bool),1)
    for i in range(L):
        c={}
        h,c['ln1']=ln_fwd(x,p[f'l{i}.ln1w'],p[f'l{i}.ln1b']); c['h']=h
        qkv=h@p[f'l{i}.qkv']+p[f'l{i}.qkbb']
        q=qkv[:,:,:D].reshape(B,T,H,hd).transpose(0,2,1,3)
        k=qkv[:,:,D:2*D].reshape(B,T,H,hd).transpose(0,2,1,3)
        v=qkv[:,:,2*D:].reshape(B,T,H,hd).transpose(0,2,1,3)
        att=(q@k.transpose(0,1,3,2))/math.sqrt(hd)
        att=np.where(mask[None,None],-1e9,att)
        att=att-att.max(-1,keepdims=True); e=np.exp(att); prob=e/e.sum(-1,keepdims=True)
        o=(prob@v).transpose(0,2,1,3).reshape(B,T,D)
        c.update(q=q,k=k,v=v,prob=prob,o=o)
        x=x+(o@p[f'l{i}.proj']+p[f'l{i}.projb'])
        h2,c['ln2']=ln_fwd(x,p[f'l{i}.ln2w'],p[f'l{i}.ln2b']); c['h2']=h2
        pre=h2@p[f'l{i}.mlp']+p[f'l{i}.mlpb']; act=np.tanh(pre); c['act']=act
        x=x+(act@p[f'l{i}.mlp2']+p[f'l{i}.mlp2b'])
        caches.append(c)
    xf,lnc=ln_fwd(x,p['lnw'],p['lnb'])
    logits=xf@p['head']+p['headb']
    out={'logits':logits,'caches':caches,'xf':xf,'lnc':lnc,'idx':idx}
    if targets is not None:
        z=logits-logits.max(-1,keepdims=True); e=np.exp(z); prob=e/e.sum(-1,keepdims=True)
        out['prob']=prob
        out['loss']=float(-np.log(prob[np.arange(B)[:,None],np.arange(T)[None],targets]+1e-9).mean())
    return out

def backward(p,cfg,out,targets):
    B,T=targets.shape; D,H,L=cfg['d'],cfg['heads'],cfg['layers']; hd=D//H
    g={k:np.zeros_like(v) for k,v in p.items()}
    dlogits=out['prob'].copy()
    dlogits[np.arange(B)[:,None],np.arange(T)[None],targets]-=1.0
    dlogits/=(B*T)
    g['head']=out['xf'].reshape(-1,D).T@dlogits.reshape(-1,cfg['vocab'])
    g['headb']=dlogits.reshape(-1,cfg['vocab']).sum(0)
    dxf=dlogits@p['head'].T
    dx,g['lnw'],g['lnb']=ln_bwd(dxf,out['lnc'])
    for i in reversed(range(L)):
        c=out['caches'][i]
        # mlp branch
        dact=dx@p[f'l{i}.mlp2'].T
        g[f'l{i}.mlp2']=c['act'].reshape(-1,cfg['ffn']).T@dx.reshape(-1,D)
        g[f'l{i}.mlp2b']=dx.reshape(-1,D).sum(0)
        dpre=dact*(1-c['act']**2)
        g[f'l{i}.mlp']=c['h2'].reshape(-1,D).T@dpre.reshape(-1,cfg['ffn'])
        g[f'l{i}.mlpb']=dpre.reshape(-1,cfg['ffn']).sum(0)
        dh2=dpre@p[f'l{i}.mlp'].T
        dx2,g[f'l{i}.ln2w'],g[f'l{i}.ln2b']=ln_bwd(dh2,c['ln2'])
        dx=dx+dx2
        # attention branch
        do=dx@p[f'l{i}.proj'].T
        g[f'l{i}.proj']=c['o'].reshape(-1,D).T@dx.reshape(-1,D)
        g[f'l{i}.projb']=dx.reshape(-1,D).sum(0)
        do4=do.reshape(B,T,H,hd).transpose(0,2,1,3)
        dprob=do4@c['v'].transpose(0,1,3,2)
        dv=c['prob'].transpose(0,1,3,2)@do4
        datt=c['prob']*(dprob-(dprob*c['prob']).sum(-1,keepdims=True))/math.sqrt(hd)
        dq=datt@c['k']; dk=datt.transpose(0,1,3,2)@c['q']
        dqkv=np.empty((B,T,3*D),np.float32)
        dqkv[:,:,:D]=dq.transpose(0,2,1,3).reshape(B,T,D)
        dqkv[:,:,D:2*D]=dk.transpose(0,2,1,3).reshape(B,T,D)
        dqkv[:,:,2*D:]=dv.transpose(0,2,1,3).reshape(B,T,D)
        g[f'l{i}.qkv']=c['h'].reshape(-1,D).T@dqkv.reshape(-1,3*D)
        g[f'l{i}.qkbb']=dqkv.reshape(-1,3*D).sum(0)
        dh=dqkv@p[f'l{i}.qkv'].T
        dx1,g[f'l{i}.ln1w'],g[f'l{i}.ln1b']=ln_bwd(dh,c['ln1'])
        dx=dx+dx1
    np.add.at(g['tok'],out['idx'].reshape(-1),dx.reshape(-1,D))
    g['pos'][:T]+=dx.sum(0)
    return {k:v.astype(np.float32) for k,v in g.items()}

def export(p,cfg,path,int8=False):
    hdr=struct.pack('<4s6I',b'AIQ1' if int8 else b'AIW1',1,cfg['vocab'],cfg['ctx'],
                    cfg['d'],cfg['layers'],cfg['heads'])  # ffn derived: stored next
    hdr+=struct.pack('<I',cfg['ffn'])
    with open(path,'wb') as f:
        f.write(hdr)
        for name in tensor_order(cfg):
            a=p[name].astype(np.float32).ravel()
            if int8:
                scale=float(np.abs(a).max()/127.0) or 1.0
                f.write(struct.pack('<f',scale))
                f.write(np.clip(np.round(a/scale),-127,127).astype(np.int8).tobytes())
            else:
                f.write(a.tobytes())
    return os.path.getsize(path)

def gradcheck():
    cfg=dict(vocab=16,ctx=8,d=16,layers=1,heads=2,ffn=32)
    rng=np.random.default_rng(0); p=init_params(cfg,rng)
    idx=rng.integers(0,16,(2,8)); tgt=rng.integers(0,16,(2,8))
    out=forward(p,cfg,idx,tgt); g=backward(p,cfg,out,tgt)
    worst=0.0
    for name in ['tok','l0.qkv','l0.mlp','head','lnw']:
        a=p[name]; flat=a.ravel(); gf=g[name].ravel()
        for j in [0,len(flat)//2,len(flat)-1]:
            old=float(flat[j]); eps=1e-3
            flat[j]=old+eps; lp=forward(p,cfg,idx,tgt)['loss']
            flat[j]=old-eps; lm=forward(p,cfg,idx,tgt)['loss']
            flat[j]=old
            num=(lp-lm)/(2*eps); ana=float(gf[j])
            rel=abs(num-ana)/max(1.0,abs(num)+abs(ana)); worst=max(worst,rel)
            print(f"gradcheck {name}[{j}] numeric={num:.5f} analytic={ana:.5f} rel={rel:.2e}")
    print(f"gradcheck worst_rel={worst:.2e} {'PASS' if worst<0.05 else 'FAIL'}")
    return worst<0.05

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--steps',type=int,default=900)
    ap.add_argument('--batch',type=int,default=16)
    ap.add_argument('--lr',type=float,default=3e-3)
    ap.add_argument('--seed',type=int,default=42)
    ap.add_argument('--gradcheck',action='store_true')
    ap.add_argument('--corpus',default='corpus/corpus.txt')
    ap.add_argument('--init',default=None,help='AIW1 weights to fine-tune from')
    args=ap.parse_args()
    if args.gradcheck:
        raise SystemExit(0 if gradcheck() else 1)
    cfg=CFG; rng=np.random.default_rng(args.seed)
    data=np.frombuffer(open(os.path.join(HERE,args.corpus),'rb').read(),dtype=np.uint8).astype(np.int64)
    data=np.clip(data,0,127)
    print(f"corpus_tokens={len(data)} cfg={cfg}")
    p=init_params(cfg,rng)
    if args.init:
        raw=open(args.init,'rb').read(); assert raw[:4]==b'AIW1'
        off=32
        for name in tensor_order(cfg):
            n=p[name].size
            p[name]=np.frombuffer(raw,dtype='<f4',count=n,offset=off).reshape(p[name].shape).copy()
            off+=4*n
        print(f"init from {args.init} bytes={len(raw)}")
    nparams=sum(v.size for v in p.values()); print(f"params={nparams}")
    m={k:np.zeros_like(v) for k,v in p.items()}; v={k:np.zeros_like(v) for k,v in p.items()}
    log=[]; t0=time.time(); T=cfg['ctx']
    # early checkpoint so an artefact exists even if killed
    export(p,cfg,os.path.join(HERE,'weights.bin'))
    for step in range(1,args.steps+1):
        ix=rng.integers(0,len(data)-T-1,args.batch)
        xb=np.stack([data[i:i+T] for i in ix]); yb=np.stack([data[i+1:i+T+1] for i in ix])
        out=forward(p,cfg,xb,yb); g=backward(p,cfg,out,yb)
        gn=math.sqrt(sum(float((x*x).sum()) for x in g.values()))
        if gn>1.0:
            for k in g: g[k]*=(1.0/gn)
        lr=args.lr*0.5*(1+math.cos(math.pi*step/args.steps))+1e-4
        for k in p:
            m[k]=0.9*m[k]+0.1*g[k]; v[k]=0.999*v[k]+0.001*g[k]**2
            mh=m[k]/(1-0.9**step); vh=v[k]/(1-0.999**step)
            p[k]-=(lr*mh/(np.sqrt(vh)+1e-8)).astype(np.float32)
        if step%50==0 or step==1:
            el=time.time()-t0
            print(f"step {step}/{args.steps} loss {out['loss']:.4f} gradnorm {gn:.2f} lr {lr:.5f} elapsed {el:.1f}s",flush=True)
            log.append(dict(step=step,loss=round(out['loss'],4),elapsed_s=round(el,1)))
            export(p,cfg,os.path.join(HERE,'weights.bin'))
    sz=export(p,cfg,os.path.join(HERE,'weights.bin'))
    sz8=export(p,cfg,os.path.join(HERE,'weights_int8.bin'),int8=True)
    meta=dict(cfg=cfg,params=int(nparams),steps=args.steps,batch=args.batch,seed=args.seed,
              final_loss=log[-1]['loss'] if log else None,weights_bytes=sz,weights_int8_bytes=sz8,
              train_seconds=round(time.time()-t0,1),log=log)
    json.dump(meta,open(os.path.join(HERE,'training_log.json'),'w'),indent=1)
    print(json.dumps({k:meta[k] for k in meta if k!='log'},indent=1))

if __name__=='__main__':
    main()
