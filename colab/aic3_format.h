/* AIC3 int8 weights format — freestanding C reader spec.
   Header: "AIC3", then 6 x int32 LE: vocab, ctx, d, layers, heads, ffn.
   Then tensors in PyTorch state_dict order, tied head.weight omitted:
     u8 name_len, name bytes, u8 ndim, ndim x int32 dims, float32 scale,
     int8 data (row-major). Dequant: w[i] = q[i] * scale.
   Tensor names: tok.weight, pos.weight, blocks.N.ln1.{weight,bias},
   blocks.N.qkv.weight, blocks.N.proj.weight, blocks.N.ln2.{weight,bias},
   blocks.N.fc.weight, blocks.N.fc2.weight, lnf.{weight,bias}.
   Inference: LayerNorm, causal SDPA (scale 1/sqrt(head_dim)), GELU exact:
   0.5*x*(1+erf(x/sqrt2)) — freestanding: tanh approx is fine at int8.
   Logits = lnf(x) @ tok.weight^T (tied). Greedy/temperature sample bytes. */
#ifndef AIC3_FORMAT_H
#define AIC3_FORMAT_H
typedef struct { int vocab, ctx, d, layers, heads, ffn; } aic3_cfg;
#endif
