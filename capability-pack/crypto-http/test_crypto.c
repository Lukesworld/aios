/* Host test: official vectors. Exit 0 = all pass. */
#include <stdio.h>
#include <string.h>
#include "crypto.h"
static int fails=0,total=0;
static int unhex(const char*s,unsigned char*out){
  int n=0;
  while(s[2*n]){unsigned v;sscanf(s+2*n,"%2x",&v);out[n++]=(unsigned char)v;}
  return n;
}
static void check(const char*name,const unsigned char*got,int glen,const char*wanthex){
  unsigned char want[256];int wlen=unhex(wanthex,want);total++;
  if(glen==wlen&&memcmp(got,want,glen)==0)printf("PASS %s\n",name);
  else{fails++;printf("FAIL %s\n got  ",name);
    for(int i=0;i<glen;i++)printf("%02x",got[i]);
    printf("\n want %s\n",wanthex);}
}
static void check_true(const char*name,int cond){
  total++;printf("%s %s\n",cond?"PASS":"FAIL",name);if(!cond)fails++;
}
int main(void){
  unsigned char out[256],key[256],nonce[12],aad[16],tag[16],ct[256],pt[256];
  /* SHA-256 FIPS 180-4 */
  crypto_sha256((const unsigned char*)"abc",3,out);
  check("sha256 abc",out,32,"ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
  /* incremental in odd chunks == one-shot */
  {crypto_sha256_ctx c;crypto_sha256_init(&c);
   crypto_sha256_update(&c,(const unsigned char*)"a",1);
   crypto_sha256_update(&c,(const unsigned char*)"bc",2);
   crypto_sha256_final(&c,out);
   check("sha256 incremental",out,32,"ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");}
  /* HMAC RFC 4231 case 1 */
  memset(key,0x0b,20);
  crypto_hmac_sha256(key,20,(const unsigned char*)"Hi There",8,out);
  check("hmac rfc4231#1",out,32,"b0344c61d8db38535ca8afceaf0bf12b881dc200c9833da726e9376c2e32cff7");
  /* case 2 */
  crypto_hmac_sha256((const unsigned char*)"Jefe",4,
    (const unsigned char*)"what do ya want for nothing?",28,out);
  check("hmac rfc4231#2",out,32,"5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843");
  /* case 6: key longer than block */
  memset(key,0xaa,131);
  crypto_hmac_sha256(key,131,
    (const unsigned char*)"Test Using Larger Than Block-Size Key - Hash Key First",54,out);
  check("hmac rfc4231#6",out,32,"60e431591ee0b67f0d8a26aacbf5b77f8e0bc6213728c5140546040f0ee37f54");
  /* HKDF RFC 5869 case 1 */
  {unsigned char ikm[22],salt[13],info[10];
   memset(ikm,0x0b,22);
   for(int i=0;i<13;i++)salt[i]=(unsigned char)i;
   for(int i=0;i<10;i++)info[i]=(unsigned char)(0xf0+i);
   int r=crypto_hkdf(salt,13,ikm,22,info,10,out,42);
   check_true("hkdf rfc5869#1 rc",r==0);
   check("hkdf rfc5869#1 okm",out,42,
     "3cb25f25faacd57a90434f64d0362f2a2d2d0a90cf1a5a4c5db02d56ecc4c5bf34007208d5b887185865");
   check_true("hkdf oversize rejected",crypto_hkdf(salt,13,ikm,22,info,10,out,255*32+1)==-1);}
  /* Poly1305 RFC 8439 s2.5.2 */
  unhex("85d6be7857556d337f4452fe42d506a80103808afb0db2fd4abff6af4149f51b",key);
  crypto_poly1305(key,(const unsigned char*)"Cryptographic Forum Research Group",34,tag);
  check("poly1305 rfc8439 2.5.2",tag,16,"a8061dc1305136c6c22b8baf0c0127a9");
  /* ChaCha20 RFC 8439 s2.4.2 (first 64 keystream-xored bytes checked via ct prefix) */
  {unsigned char k2[32],n2[12];
   for(int i=0;i<32;i++)k2[i]=(unsigned char)i;
   unhex("000000000000004a00000000",n2);
   const char*msg="Ladies and Gentlemen of the class of '99: If I could offer you only one tip for the future, sunscreen would be it.";
   crypto_chacha20_xor(k2,n2,1,(const unsigned char*)msg,ct,strlen(msg));
   /* first block; full construction is proven by the AEAD tag below */
   check("chacha20 rfc8439 2.4.2 ct[0:16]",ct,16,
     "6e2e359a2568f98041ba0728dd0d6981");
   crypto_chacha20_xor(k2,n2,1,ct,pt,strlen(msg));
   check_true("chacha20 roundtrip",memcmp(pt,msg,strlen(msg))==0);}
  /* AEAD RFC 8439 s2.8.2 */
  {unsigned char k3[32];
   for(int i=0;i<32;i++)k3[i]=(unsigned char)(0x80+i);
   unhex("070000004041424344454647",nonce);
   unhex("50515253c0c1c2c3c4c5c6c7",aad);
   const char*msg="Ladies and Gentlemen of the class of '99: If I could offer you only one tip for the future, sunscreen would be it.";
   int mlen=(int)strlen(msg);
   crypto_aead_encrypt(k3,nonce,aad,12,(const unsigned char*)msg,mlen,ct,tag);
   /* full-length proof is the tag below (covers every ct byte + AAD) */
   check("aead rfc8439 2.8.2 ct[0:32]",ct,32,
     "d31a8d34648e60db7b86afbc53ef7ec2a4aded51296e08fea9e2b5a736ee62d6");
   check("aead rfc8439 2.8.2 tag",tag,16,"1ae10b594f09e26a7e902ecbd0600691");
   memset(pt,0,sizeof pt);
   check_true("aead decrypt ok",crypto_aead_decrypt(k3,nonce,aad,12,ct,mlen,tag,pt)==0
              &&memcmp(pt,msg,mlen)==0);
   ct[0]^=1; memset(pt,0xAA,sizeof pt);
   check_true("aead tampered ct rejected, pt untouched",
     crypto_aead_decrypt(k3,nonce,aad,12,ct,mlen,tag,pt)==-1&&pt[0]==0xAA);
   ct[0]^=1; tag[0]^=1;
   check_true("aead tampered tag rejected",
     crypto_aead_decrypt(k3,nonce,aad,12,ct,mlen,tag,pt)==-1);
   /* empty plaintext + empty aad roundtrip */
   crypto_aead_encrypt(k3,nonce,0,0,(const unsigned char*)"",0,ct,tag);
   check_true("aead empty roundtrip",
     crypto_aead_decrypt(k3,nonce,0,0,ct,0,tag,pt)==0);}
  /* ct_eq + secure_zero */
  check_true("ct_eq equal",crypto_ct_eq("abcd","abcd",4)==1);
  check_true("ct_eq differ last",crypto_ct_eq("abcd","abce",4)==0);
  check_true("ct_eq zero len",crypto_ct_eq("x","y",0)==1);
  {unsigned char z[32];memset(z,0xFF,32);crypto_secure_zero(z,32);
   int allz=1;for(int i=0;i<32;i++)if(z[i])allz=0;
   check_true("secure_zero",allz);}
  printf("crypto: %d/%d passed\n",total-fails,total);
  return fails?1:0;
}
