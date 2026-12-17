/* AIC3 reader + incremental inference. Format: see ai-core-colab/aic3_format.h
   Host build uses malloc; guest build can supply AIC3_ALLOC/AIC3_FREE hooks. */
#ifndef AIC3_H
#define AIC3_H
#include <stdint.h>
#include <stddef.h>
typedef struct { const char *name; int ndim; int dims[4]; float scale; const int8_t *q; size_t n; } aic3_tensor;
typedef struct {
  int vocab, ctx, d, layers, heads, ffn, nt;
  aic3_tensor t[160];
  float *x, *xn, *qkv, *att, *ff, *logits, *kcache, *vcache; /* k/v: layers*ctx*d */
} aic3_model;
int  aic3_load(const uint8_t *buf, size_t len, aic3_model *m); /* 0 ok, <0 err */
void aic3_free(aic3_model *m);
const aic3_tensor *aic3_find(const aic3_model *m, const char *name);
/* Feed one byte token at position pos (0-based, <ctx), fill logits, return argmax. */
int  aic3_next(aic3_model *m, int token, int pos);
/* Greedy generate n bytes after prompt; out must hold prompt_len+n. Returns total len or <0. */
int  aic3_generate(aic3_model *m, const uint8_t *prompt, int plen, uint8_t *out, int n);
#endif
