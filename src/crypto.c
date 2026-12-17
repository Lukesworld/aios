/* Freestanding: no libc calls, no heap, no mutable globals. See crypto.h. */
#include "crypto.h"

void crypto_secure_zero(void *p, cu64 n){
  volatile cu8 *v=(volatile cu8*)p;
  for(cu64 i=0;i<n;i++) v[i]=0;
  __asm__ volatile("" ::: "memory");
}
int crypto_ct_eq(const void *a,const void *b,cu64 n){
  const cu8 *x=(const cu8*)a,*y=(const cu8*)b; cu8 d=0;
  for(cu64 i=0;i<n;i++) d|=(cu8)(x[i]^y[i]);
  return d==0;
}
static void cmemcpy(void*d,const void*s,cu64 n){cu8*dd=d;const cu8*ss=s;for(cu64 i=0;i<n;i++)dd[i]=ss[i];}
static void cmemset(void*d,int v,cu64 n){cu8*dd=d;for(cu64 i=0;i<n;i++)dd[i]=(cu8)v;}
static cu32 load32le(const cu8*p){return (cu32)p[0]|((cu32)p[1]<<8)|((cu32)p[2]<<16)|((cu32)p[3]<<24);}
static void store32le(cu8*p,cu32 v){p[0]=v;p[1]=v>>8;p[2]=v>>16;p[3]=v>>24;}
static void store64le(cu8*p,cu64 v){for(int i=0;i<8;i++)p[i]=(cu8)(v>>(8*i));}

/* ---------------- SHA-256 ---------------- */
#define ROR(x,n) (((x)>>(n))|((x)<<(32-(n))))
static const cu32 K256[64]={
0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2};
static void sha_block(cu32 h[8],const cu8*p){
  cu32 w[64];
  for(int i=0;i<16;i++) w[i]=((cu32)p[i*4]<<24)|((cu32)p[i*4+1]<<16)|((cu32)p[i*4+2]<<8)|p[i*4+3];
  for(int i=16;i<64;i++){cu32 s0=ROR(w[i-15],7)^ROR(w[i-15],18)^(w[i-15]>>3);
    cu32 s1=ROR(w[i-2],17)^ROR(w[i-2],19)^(w[i-2]>>10); w[i]=w[i-16]+s0+w[i-7]+s1;}
  cu32 a=h[0],b=h[1],c=h[2],d=h[3],e=h[4],f=h[5],g=h[6],hh=h[7];
  for(int i=0;i<64;i++){
    cu32 S1=ROR(e,6)^ROR(e,11)^ROR(e,25), ch=(e&f)^(~e&g);
    cu32 t1=hh+S1+ch+K256[i]+w[i];
    cu32 S0=ROR(a,2)^ROR(a,13)^ROR(a,22), mj=(a&b)^(a&c)^(b&c);
    cu32 t2=S0+mj; hh=g;g=f;f=e;e=d+t1;d=c;c=b;b=a;a=t1+t2;}
  h[0]+=a;h[1]+=b;h[2]+=c;h[3]+=d;h[4]+=e;h[5]+=f;h[6]+=g;h[7]+=hh;
  crypto_secure_zero(w,sizeof w);
}
void crypto_sha256_init(crypto_sha256_ctx*c){
  c->h[0]=0x6a09e667;c->h[1]=0xbb67ae85;c->h[2]=0x3c6ef372;c->h[3]=0xa54ff53a;
  c->h[4]=0x510e527f;c->h[5]=0x9b05688c;c->h[6]=0x1f83d9ab;c->h[7]=0x5be0cd19;
  c->total=0;c->buflen=0;
}
void crypto_sha256_update(crypto_sha256_ctx*c,const cu8*data,cu64 len){
  c->total+=len;
  while(len){
    int take=64-c->buflen; if((cu64)take>len)take=(int)len;
    cmemcpy(c->buf+c->buflen,data,(cu64)take);
    c->buflen+=take; data+=take; len-=(cu64)take;
    if(c->buflen==64){sha_block(c->h,c->buf);c->buflen=0;}
  }
}
void crypto_sha256_final(crypto_sha256_ctx*c,cu8 out[32]){
  cu64 bits=c->total*8;
  cu8 pad=0x80; crypto_sha256_update(c,&pad,1);
  /* total is now wrong for padding loop bookkeeping; drive off buflen only */
  cu8 zero=0;
  while(c->buflen!=56) crypto_sha256_update(c,&zero,1);
  cu8 lb[8]; for(int i=0;i<8;i++)lb[i]=(cu8)(bits>>(56-8*i));
  crypto_sha256_update(c,lb,8);
  for(int i=0;i<8;i++){out[i*4]=(cu8)(c->h[i]>>24);out[i*4+1]=(cu8)(c->h[i]>>16);
    out[i*4+2]=(cu8)(c->h[i]>>8);out[i*4+3]=(cu8)c->h[i];}
  crypto_secure_zero(c,sizeof *c);
}
void crypto_sha256(const cu8*data,cu64 len,cu8 out[32]){
  crypto_sha256_ctx c; crypto_sha256_init(&c);
  crypto_sha256_update(&c,data,len); crypto_sha256_final(&c,out);
}

/* ---------------- HMAC / HKDF ---------------- */
void crypto_hmac_sha256(const cu8*key,cu64 klen,const cu8*msg,cu64 mlen,cu8 out[32]){
  cu8 k[64],pad[64],inner[32];
  cmemset(k,0,64);
  if(klen>64) crypto_sha256(key,klen,k); else if(klen) cmemcpy(k,key,klen);
  crypto_sha256_ctx c;
  for(int i=0;i<64;i++)pad[i]=(cu8)(k[i]^0x36);
  crypto_sha256_init(&c); crypto_sha256_update(&c,pad,64);
  crypto_sha256_update(&c,msg,mlen); crypto_sha256_final(&c,inner);
  for(int i=0;i<64;i++)pad[i]=(cu8)(k[i]^0x5c);
  crypto_sha256_init(&c); crypto_sha256_update(&c,pad,64);
  crypto_sha256_update(&c,inner,32); crypto_sha256_final(&c,out);
  crypto_secure_zero(k,sizeof k); crypto_secure_zero(pad,sizeof pad);
  crypto_secure_zero(inner,sizeof inner);
}
void crypto_hkdf_extract(const cu8*salt,cu64 slen,const cu8*ikm,cu64 ilen,cu8 prk[32]){
  cu8 zeros[32]; cmemset(zeros,0,32);
  if(!salt||!slen){salt=zeros;slen=32;}
  crypto_hmac_sha256(salt,slen,ikm,ilen,prk);
}
int crypto_hkdf_expand(const cu8 prk[32],const cu8*info,cu64 ilen,cu8*out,cu64 olen){
  if(olen>255u*32u) return -1;
  cu8 t[32]; cu64 done=0; cu8 ctr=1;
  while(done<olen){
    /* HMAC(prk, T_prev || info || ctr) — incremental via manual HMAC */
    cu8 k[64],pad[64],inner[32];
    cmemset(k,0,64); cmemcpy(k,prk,32);
    crypto_sha256_ctx c;
    for(int i=0;i<64;i++)pad[i]=(cu8)(k[i]^0x36);
    crypto_sha256_init(&c); crypto_sha256_update(&c,pad,64);
    if(done) crypto_sha256_update(&c,t,32);
    if(ilen) crypto_sha256_update(&c,info,ilen);
    crypto_sha256_update(&c,&ctr,1); crypto_sha256_final(&c,inner);
    for(int i=0;i<64;i++)pad[i]=(cu8)(k[i]^0x5c);
    crypto_sha256_init(&c); crypto_sha256_update(&c,pad,64);
    crypto_sha256_update(&c,inner,32); crypto_sha256_final(&c,t);
    crypto_secure_zero(k,sizeof k); crypto_secure_zero(pad,sizeof pad);
    crypto_secure_zero(inner,sizeof inner);
    cu64 take=olen-done; if(take>32)take=32;
    cmemcpy(out+done,t,take); done+=take; ctr++;
  }
  crypto_secure_zero(t,sizeof t);
  return 0;
}
int crypto_hkdf(const cu8*salt,cu64 slen,const cu8*ikm,cu64 ilen,
                const cu8*info,cu64 infolen,cu8*out,cu64 olen){
  cu8 prk[32]; crypto_hkdf_extract(salt,slen,ikm,ilen,prk);
  int r=crypto_hkdf_expand(prk,info,infolen,out,olen);
  crypto_secure_zero(prk,sizeof prk);
  return r;
}

/* ---------------- ChaCha20 ---------------- */
#define ROTL(x,n) (((x)<<(n))|((x)>>(32-(n))))
#define QR(s,a,b,c,d) do{ \
  s[a]+=s[b]; s[d]^=s[a]; s[d]=ROTL(s[d],16); \
  s[c]+=s[d]; s[b]^=s[c]; s[b]=ROTL(s[b],12); \
  s[a]+=s[b]; s[d]^=s[a]; s[d]=ROTL(s[d],8);  \
  s[c]+=s[d]; s[b]^=s[c]; s[b]=ROTL(s[b],7); }while(0)
static void chacha_block(const cu8 key[32],const cu8 nonce[12],cu32 counter,cu8 out[64]){
  cu32 s[16],w[16];
  s[0]=0x61707865;s[1]=0x3320646e;s[2]=0x79622d32;s[3]=0x6b206574;
  for(int i=0;i<8;i++)s[4+i]=load32le(key+i*4);
  s[12]=counter;
  for(int i=0;i<3;i++)s[13+i]=load32le(nonce+i*4);
  for(int i=0;i<16;i++)w[i]=s[i];
  for(int r=0;r<10;r++){
    QR(w,0,4,8,12); QR(w,1,5,9,13); QR(w,2,6,10,14); QR(w,3,7,11,15);
    QR(w,0,5,10,15); QR(w,1,6,11,12); QR(w,2,7,8,13); QR(w,3,4,9,14);
  }
  for(int i=0;i<16;i++)store32le(out+i*4,w[i]+s[i]);
  crypto_secure_zero(s,sizeof s); crypto_secure_zero(w,sizeof w);
}
void crypto_chacha20_xor(const cu8 key[32],const cu8 nonce[12],cu32 counter,
                         const cu8*in,cu8*out,cu64 len){
  cu8 ks[64];
  while(len){
    chacha_block(key,nonce,counter++,ks);
    cu64 take=len>64?64:len;
    for(cu64 i=0;i<take;i++)out[i]=(cu8)(in[i]^ks[i]);
    in+=take; out+=take; len-=take;
  }
  crypto_secure_zero(ks,sizeof ks);
}

/* ---------------- Poly1305 (26-bit limbs, donna-32 style) ---------------- */
typedef struct { cu64 h[5],r[5],s[4]; cu8 buf[16]; int buflen; } poly_ctx;
static void poly_init(poly_ctx*c,const cu8 key[32]){
  cu32 t0=load32le(key),t1=load32le(key+4),t2=load32le(key+8),t3=load32le(key+12);
  c->r[0]=t0&0x3ffffff;
  c->r[1]=((t0>>26)|(t1<<6))&0x3ffff03;
  c->r[2]=((t1>>20)|(t2<<12))&0x3ffc0ff;
  c->r[3]=((t2>>14)|(t3<<18))&0x3f03fff;
  c->r[4]=(t3>>8)&0x00fffff;
  for(int i=0;i<5;i++)c->h[i]=0;
  for(int i=0;i<4;i++)c->s[i]=load32le(key+16+i*4);
  c->buflen=0;
}
static void poly_block(poly_ctx*c,const cu8 m[16],int final_partial){
  cu32 t0=load32le(m),t1=load32le(m+4),t2=load32le(m+8),t3=load32le(m+12);
  cu64 *h=c->h,*r=c->r;
  h[0]+=t0&0x3ffffff;
  h[1]+=((t0>>26)|(t1<<6))&0x3ffffff;
  h[2]+=((t1>>20)|(t2<<12))&0x3ffffff;
  h[3]+=((t2>>14)|(t3<<18))&0x3ffffff;
  h[4]+=(t3>>8)|(final_partial?0:(cu64)1<<24);
  cu64 s1=r[1]*5,s2=r[2]*5,s3=r[3]*5,s4=r[4]*5;
  cu64 d0=h[0]*r[0]+h[1]*s4+h[2]*s3+h[3]*s2+h[4]*s1;
  cu64 d1=h[0]*r[1]+h[1]*r[0]+h[2]*s4+h[3]*s3+h[4]*s2;
  cu64 d2=h[0]*r[2]+h[1]*r[1]+h[2]*r[0]+h[3]*s4+h[4]*s3;
  cu64 d3=h[0]*r[3]+h[1]*r[2]+h[2]*r[1]+h[3]*r[0]+h[4]*s4;
  cu64 d4=h[0]*r[4]+h[1]*r[3]+h[2]*r[2]+h[3]*r[1]+h[4]*r[0];
  cu64 carry;
  carry=d0>>26; h[0]=d0&0x3ffffff;
  d1+=carry; carry=d1>>26; h[1]=d1&0x3ffffff;
  d2+=carry; carry=d2>>26; h[2]=d2&0x3ffffff;
  d3+=carry; carry=d3>>26; h[3]=d3&0x3ffffff;
  d4+=carry; carry=d4>>26; h[4]=d4&0x3ffffff;
  h[0]+=carry*5; carry=h[0]>>26; h[0]&=0x3ffffff; h[1]+=carry;
}
static void poly_update(poly_ctx*c,const cu8*data,cu64 len){
  while(len){
    int take=16-c->buflen; if((cu64)take>len)take=(int)len;
    cmemcpy(c->buf+c->buflen,data,(cu64)take);
    c->buflen+=take; data+=take; len-=(cu64)take;
    if(c->buflen==16){poly_block(c,c->buf,0);c->buflen=0;}
  }
}
static void poly_final(poly_ctx*c,cu8 tag[16]){
  if(c->buflen){
    c->buf[c->buflen]=1;
    for(int i=c->buflen+1;i<16;i++)c->buf[i]=0;
    poly_block(c,c->buf,1);
  }
  cu64 *h=c->h,carry;
  carry=h[1]>>26; h[1]&=0x3ffffff; h[2]+=carry;
  carry=h[2]>>26; h[2]&=0x3ffffff; h[3]+=carry;
  carry=h[3]>>26; h[3]&=0x3ffffff; h[4]+=carry;
  carry=h[4]>>26; h[4]&=0x3ffffff; h[0]+=carry*5;
  carry=h[0]>>26; h[0]&=0x3ffffff; h[1]+=carry;
  /* g = h + 5 - 2^130 ; select g if h >= p, else h */
  cu64 g[5];
  g[0]=h[0]+5; carry=g[0]>>26; g[0]&=0x3ffffff;
  g[1]=h[1]+carry; carry=g[1]>>26; g[1]&=0x3ffffff;
  g[2]=h[2]+carry; carry=g[2]>>26; g[2]&=0x3ffffff;
  g[3]=h[3]+carry; carry=g[3]>>26; g[3]&=0x3ffffff;
  g[4]=h[4]+carry-(cu64)(1<<26);
  cu64 mask=(g[4]>>63)-1; /* all-ones if h>=p (g4 non-negative), else 0 */
  cu64 nmask=~mask;
  for(int i=0;i<5;i++)h[i]=(h[i]&nmask)|(g[i]&mask);
  cu64 f0=h[0]|(h[1]<<26), f1=(h[1]>>6)|(h[2]<<20);
  cu64 f2=(h[2]>>12)|(h[3]<<14), f3=(h[3]>>18)|(h[4]<<8);
  cu64 acc;
  acc=(f0&0xffffffff)+c->s[0]; store32le(tag,(cu32)acc);
  acc=(f1&0xffffffff)+c->s[1]+(acc>>32); store32le(tag+4,(cu32)acc);
  acc=(f2&0xffffffff)+c->s[2]+(acc>>32); store32le(tag+8,(cu32)acc);
  acc=(f3&0xffffffff)+c->s[3]+(acc>>32); store32le(tag+12,(cu32)acc);
  crypto_secure_zero(c,sizeof *c);
}
void crypto_poly1305(const cu8 key[32],const cu8*msg,cu64 len,cu8 tag[16]){
  poly_ctx c; poly_init(&c,key); poly_update(&c,msg,len); poly_final(&c,tag);
}

/* ---------------- AEAD (RFC 8439 s2.8) ---------------- */
static void aead_tag(const cu8 key[32],const cu8 nonce[12],
                     const cu8*aad,cu64 aadlen,const cu8*ct,cu64 len,cu8 tag[16]){
  cu8 block[64]; chacha_block(key,nonce,0,block);
  poly_ctx c; poly_init(&c,block);
  crypto_secure_zero(block,sizeof block);
  static const cu8 pad[16]={0};
  if(aadlen){poly_update(&c,aad,aadlen);
    if(aadlen%16)poly_update(&c,pad,16-(aadlen%16));}
  if(len){poly_update(&c,ct,len);
    if(len%16)poly_update(&c,pad,16-(len%16));}
  cu8 lens[16]; store64le(lens,aadlen); store64le(lens+8,len);
  poly_update(&c,lens,16);
  poly_final(&c,tag);
}
void crypto_aead_encrypt(const cu8 key[32],const cu8 nonce[12],
                         const cu8*aad,cu64 aadlen,
                         const cu8*pt,cu64 len,cu8*ct,cu8 tag[16]){
  crypto_chacha20_xor(key,nonce,1,pt,ct,len);
  aead_tag(key,nonce,aad,aadlen,ct,len,tag);
}
int crypto_aead_decrypt(const cu8 key[32],const cu8 nonce[12],
                        const cu8*aad,cu64 aadlen,
                        const cu8*ct,cu64 len,const cu8 tag[16],cu8*pt){
  cu8 expect[16];
  aead_tag(key,nonce,aad,aadlen,ct,len,expect);
  int ok=crypto_ct_eq(expect,tag,16);
  crypto_secure_zero(expect,sizeof expect);
  if(!ok) return -1;
  crypto_chacha20_xor(key,nonce,1,ct,pt,len);
  return 0;
}
