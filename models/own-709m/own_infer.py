#!/usr/bin/env python3
"""Host-tier inference for AIOS own 708.9M AIC3 int8 weights (step 700).
Format (reverse-verified from file size/offsets): 'AIC3' + int32 d,layers,heads,vocab;
then state-dict order: embed(scale f32 + int8), per layer [rms1 f32, q,k,v,o
(scale+int8), rms2 f32, gate,up,down (scale+int8)], final rms f32, head(scale+int8).
Byte vocab 256, RoPE, RMSNorm, SwiGLU, tied head exported separately.
mmap + chunked dequant matvec: RAM-light, CPU only."""
import argparse, json, math, os, struct, sys, time
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))

class AIC3:
    def __init__(self, path):
        self.mm = np.memmap(path, dtype=np.uint8, mode='r')
        assert bytes(self.mm[:4]) == b'AIC3', 'bad magic'
        self.d, self.layers, self.heads, self.vocab = struct.unpack('<4i', bytes(self.mm[4:20]))
        self.ffn = 5504; self.seq = 512; self.hd = self.d // self.heads
        self.tensors = {}; off = 20
        def mat(name, rows, cols):
            nonlocal off
            scale = struct.unpack('<f', bytes(self.mm[off:off+4]))[0]; off += 4
            self.tensors[name] = (off, rows, cols, scale); off += rows * cols
        def norm(name):
            nonlocal off
            self.tensors[name] = (off, self.d, 1, None); off += self.d * 4 + 4  # trailing f32 per norm (exact-fit verified)
        mat('embed', self.vocab, self.d)
        for i in range(self.layers):
            norm(f'l{i}.rms1')
            mat(f'l{i}.qkv', 3*self.d, self.d); mat(f'l{i}.o', self.d, self.d)
            norm(f'l{i}.rms2')
            mat(f'l{i}.gate', self.ffn, self.d); mat(f'l{i}.up', self.ffn, self.d)
            mat(f'l{i}.down', self.d, self.ffn)
        norm('rmsf'); mat('head', self.vocab, self.d)
        self.end = off; self.filesize = len(self.mm)
    def matvec(self, name, x):
        off, rows, cols, scale = self.tensors[name]
        out = np.empty(rows, dtype=np.float32); CH = 512
        for r in range(0, rows, CH):
            n = min(CH, rows - r)
            w = self.mm[off + r*cols: off + (r+n)*cols].view(np.int8).reshape(n, cols)
            out[r:r+n] = (w.astype(np.float32) @ x) * scale
        return out
    def embed_row(self, tok):
        off, rows, cols, scale = self.tensors['embed']
        return self.mm[off+tok*cols: off+(tok+1)*cols].view(np.int8).astype(np.float32) * scale
    def norm_w(self, name):
        off = self.tensors[name][0]
        return np.frombuffer(bytes(self.mm[off:off+self.d*4]), dtype='<f4').astype(np.float32)

def rms(x, w, eps=1e-5):
    return x / math.sqrt(float(np.mean(x*x)) + eps) * w

def rope(v, pos, hd):
    # v: (heads, hd); rotate pairs (2i,2i+1), theta 10000^(-2i/hd)
    i = np.arange(hd//2, dtype=np.float32)
    ang = pos * (10000.0 ** (-2*i/hd))
    c, s = np.cos(ang), np.sin(ang)
    a, b = v[:, 0::2].copy(), v[:, 1::2].copy()
    v[:, 0::2] = a*c - b*s; v[:, 1::2] = a*s + b*c
    return v

def generate(model, prompt, n_new, temp=0.8, seed=1):
    rng = np.random.default_rng(seed)
    toks = list(prompt.encode('utf-8', 'replace')) or [10]
    K = [[] for _ in range(model.layers)]; V = [[] for _ in range(model.layers)]
    out = bytearray(); t0 = time.time(); logits = None
    for step in range(len(toks) + n_new):
        tok = toks[step] if step < len(toks) else int(out[-1])
        pos = step
        x = model.embed_row(tok)
        for li in range(model.layers):
            h = rms(x, model.norm_w(f'l{li}.rms1'))
            qkv = model.matvec(f'l{li}.qkv', h)
            q = rope(qkv[:model.d].reshape(model.heads, model.hd), pos, model.hd)
            k = rope(qkv[model.d:2*model.d].reshape(model.heads, model.hd), pos, model.hd)
            v = qkv[2*model.d:].reshape(model.heads, model.hd)
            K[li].append(k); V[li].append(v)
            Ks = np.stack(K[li]); Vs = np.stack(V[li])          # (T,heads,hd)
            att = np.einsum('hd,thd->ht', q, Ks) / math.sqrt(model.hd)
            att -= att.max(axis=1, keepdims=True); att = np.exp(att)
            att /= att.sum(axis=1, keepdims=True)
            ctx = np.einsum('ht,thd->hd', att, Vs).reshape(model.d)
            x = x + model.matvec(f'l{li}.o', ctx)
            h = rms(x, model.norm_w(f'l{li}.rms2'))
            g = model.matvec(f'l{li}.gate', h); u = model.matvec(f'l{li}.up', h)
            x = x + model.matvec(f'l{li}.down', (g/(1+np.exp(-g))) * u)
        logits = model.matvec('head', rms(x, model.norm_w('rmsf')))
        if step >= len(toks) - 1 and len(out) < n_new:
            if temp <= 0: nxt = int(np.argmax(logits))
            else:
                p = np.exp((logits - logits.max())/temp); p /= p.sum()
                nxt = int(rng.choice(model.vocab, p=p))
            out.append(nxt)
            print(f'  [{len(out)}/{n_new}] {time.time()-t0:.1f}s', file=sys.stderr, flush=True)
    return bytes(out), logits

if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('--prompt', default='The capital of France is')
    ap.add_argument('--tokens', type=int, default=48); ap.add_argument('--temp', type=float, default=0.8)
    ap.add_argument('--weights', default=os.path.join(HERE, 'weights_int8.bin'))
    a = ap.parse_args(); t0 = time.time()
    m = AIC3(a.weights)
    print(json.dumps({'d': m.d, 'layers': m.layers, 'heads': m.heads, 'vocab': m.vocab,
                      'parsed_end': m.end, 'filesize': m.filesize, 'trailing': m.filesize-m.end}))
    gen, logits = generate(m, a.prompt, a.tokens, a.temp)
    print('PROMPT:', repr(a.prompt)); print('GEN:', repr(gen.decode('utf-8', 'replace')))
    print(json.dumps({'seconds': round(time.time()-t0, 1), 'gen_bytes': len(gen),
                      'top5_next': np.argsort(logits)[-5:][::-1].tolist()}))
