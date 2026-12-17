/* AIOS crypto pack — freestanding, no libc, no heap, no globals.
 * Lengths are unsigned long (== kernel u64 on x86_64). All buffers caller-owned.
 * Includes its own incremental SHA-256 because k.h sha256() is one-shot only,
 * which cannot do HMAC/HKDF over arbitrary-length input without a heap buffer.
 * The one-shot kernel sha256() stays as-is; this core is cross-checked against
 * the FIPS 180-4 "abc" vector in test_crypto.c. */
#ifndef AIOS_CRYPTO_H
#define AIOS_CRYPTO_H
typedef unsigned char cu8;
typedef unsigned int cu32;
typedef unsigned long cu64; /* 64-bit on x86_64 kernel and host */

void crypto_secure_zero(void *p, cu64 n);
/* 1 if equal, 0 if not. Runtime depends only on n. */
int crypto_ct_eq(const void *a, const void *b, cu64 n);

/* SHA-256 (FIPS 180-4), incremental */
typedef struct { cu32 h[8]; cu64 total; cu8 buf[64]; int buflen; } crypto_sha256_ctx;
void crypto_sha256_init(crypto_sha256_ctx *c);
void crypto_sha256_update(crypto_sha256_ctx *c, const cu8 *data, cu64 len);
void crypto_sha256_final(crypto_sha256_ctx *c, cu8 out[32]); /* zeroes ctx */
void crypto_sha256(const cu8 *data, cu64 len, cu8 out[32]);

/* HMAC-SHA256 (RFC 2104 / RFC 4231) */
void crypto_hmac_sha256(const cu8 *key, cu64 klen, const cu8 *msg, cu64 mlen, cu8 out[32]);

/* HKDF-SHA256 (RFC 5869). salt may be NULL/0 (=> 32 zero bytes).
 * crypto_hkdf returns 0 ok, -1 if olen > 255*32. */
void crypto_hkdf_extract(const cu8 *salt, cu64 slen, const cu8 *ikm, cu64 ilen, cu8 prk[32]);
int crypto_hkdf_expand(const cu8 prk[32], const cu8 *info, cu64 ilen, cu8 *out, cu64 olen);
int crypto_hkdf(const cu8 *salt, cu64 slen, const cu8 *ikm, cu64 ilen,
                const cu8 *info, cu64 infolen, cu8 *out, cu64 olen);

/* ChaCha20 stream (RFC 8439 s2.4). in==out allowed. Caller must never reuse
 * (key,nonce) and must keep len < 2^32 blocks; counter wraps silently. */
void crypto_chacha20_xor(const cu8 key[32], const cu8 nonce[12], cu32 counter,
                         const cu8 *in, cu8 *out, cu64 len);
/* Poly1305 one-time MAC (RFC 8439 s2.5). Key must be unique per message. */
void crypto_poly1305(const cu8 key[32], const cu8 *msg, cu64 len, cu8 tag[16]);

/* ChaCha20-Poly1305 AEAD (RFC 8439 s2.8). in==out allowed.
 * decrypt returns 0 on success; on tag mismatch returns -1 and writes nothing
 * to pt (tag is verified before any plaintext is produced). */
void crypto_aead_encrypt(const cu8 key[32], const cu8 nonce[12],
                         const cu8 *aad, cu64 aadlen,
                         const cu8 *pt, cu64 len, cu8 *ct, cu8 tag[16]);
int crypto_aead_decrypt(const cu8 key[32], const cu8 nonce[12],
                        const cu8 *aad, cu64 aadlen,
                        const cu8 *ct, cu64 len, const cu8 tag[16], cu8 *pt);
#endif
