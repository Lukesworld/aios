/* ai_core.h - tiny byte-level transformer inference, freestanding-friendly.
 * No malloc, no libc calls in ai_core.c. Caller supplies weights (AIW1
 * float32 or AIQ1 int8, see README-AI-CORE.md) and a float scratch buffer
 * that ai_init fills with dequantised weights; model pointers aim into it.
 * Limits below are compile-time maxima; larger models need a rebuild. */
#ifndef AI_CORE_H
#define AI_CORE_H
#include <stddef.h>
#include <stdint.h>

#define AI_MAX_VOCAB 128
#define AI_MAX_CTX   64
#define AI_MAX_D     64
#define AI_MAX_LAYERS 4
#define AI_MAX_HEADS 8
#define AI_MAX_FFN   256

typedef struct {
    int vocab, ctx, d, layers, heads, ffn;
    const float *tok, *pos;
    const float *ln1w[AI_MAX_LAYERS], *ln1b[AI_MAX_LAYERS];
    const float *qkv[AI_MAX_LAYERS], *qkbb[AI_MAX_LAYERS];
    const float *proj[AI_MAX_LAYERS], *projb[AI_MAX_LAYERS];
    const float *ln2w[AI_MAX_LAYERS], *ln2b[AI_MAX_LAYERS];
    const float *mlp[AI_MAX_LAYERS], *mlpb[AI_MAX_LAYERS];
    const float *mlp2[AI_MAX_LAYERS], *mlp2b[AI_MAX_LAYERS];
    const float *lnw, *lnb, *head, *headb;
    int nparams;
} ai_model;

/* Floats of scratch ai_init needs for a weights blob (0 = bad header). */
size_t ai_scratch_floats(const void *weights, size_t len);
/* Parse + dequantise. Returns 0 on success, negative on error. */
int ai_init(const void *weights, size_t len, float *scratch,
            size_t scratch_floats, ai_model *out);
/* Logits for the next byte after ctx[0..n). logits needs vocab floats. */
void ai_forward(const ai_model *m, const uint8_t *ctx, int n, float *logits);
/* Generate up to max_new bytes after prompt, writing to out (NUL-terminated
 * if cap allows). temperature<=0 = greedy. Deterministic for a given seed.
 * Stops early at a double newline if stop_blank_line. Returns bytes written. */
int ai_generate(const ai_model *m, const char *prompt, char *out, size_t cap,
                int max_new, float temperature, uint32_t seed,
                int stop_blank_line);
#endif
