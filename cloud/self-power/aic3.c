#include "aic3.h"
#include <string.h>
#include <stdio.h> /* snprintf only; guest build can shim */
#include <math.h>
#ifndef AIC3_ALLOC
#include <stdlib.h>
#define AIC3_ALLOC(n) malloc(n)
#define AIC3_FREE(p) free(p)
#endif
static int32_t rd32(const uint8_t*p){return (int32_t)(p[0]|p[1]<<8|p[2]<<16|((uint32_t)p[3]<<24));}
static float rdf(const uint8_t*p){uint32_t u=(uint32_t)rd32(p);float f;memcpy(&f,&u,4);return f;}
int aic3_load(const uint8_t*buf,size_t len,aic3_model*m){
  if(!buf||!m||len<28||memcmp(buf,"AIC3",4))return -1;
  memset(m,0,sizeof(*m));
  m->vocab=rd32(buf+4);m->ctx=rd32(buf+8);m->d=rd32(buf+12);
  m->layers=rd32(buf+16);m->heads=rd32(buf+20);m->ffn=rd32(buf+24);
  if(m->vocab<=0||m->ctx<=0||m->d<=0||m->layers<=0||m->heads<=0||m->ffn<=0)return -2;
  if(m->d%m->heads)return -3;
  size_t o=28;
  while(o<len){
    if(m->nt>=160)return -4;
    aic3_tensor*t=&m->t[m->nt];
    int nl=buf[o++]; if(o+nl+1>len)return -5;
    /* names are not NUL-terminated in file; copy into static pool via alloc */
    char*nm=AIC3_ALLOC(nl+1); if(!nm)return -6; memcpy(nm,buf+o,nl);nm[nl]=0;o+=nl;
    t->name=nm; t->ndim=buf[o++];
    if(t->ndim<1||t->ndim>4||o+4*(size_t)t->ndim+4>len)return -7;
    t->n=1; for(int i=0;i<t->ndim;i++){t->dims[i]=rd32(buf+o);o+=4;if(t->dims[i]<=0)return -8;t->n*=(size_t)t->dims[i];}
    t->scale=rdf(buf+o);o+=4;
    if(o+t->n>len)return -9;
    t->q=(const int8_t*)(buf+o); o+=t->n; m->nt++;
  }
  if(o!=len)return -10;
  int d=m->d;
  m->x=AIC3_ALLOC(d*4);m->xn=AIC3_ALLOC(d*4);m->qkv=AIC3_ALLOC(3*d*4);
  m->att=AIC3_ALLOC(d*4);m->ff=AIC3_ALLOC(m->ffn*4);m->logits=AIC3_ALLOC(m->vocab*4);
  m->kcache=AIC3_ALLOC((size_t)m->layers*m->ctx*d*4);
  m->vcache=AIC3_ALLOC((size_t)m->layers*m->ctx*d*4);
  if(!m->x||!m->xn||!m->qkv||!m->att||!m->ff||!m->logits||!m->kcache||!m->vcache)return -11;
  /* required tensors present? */
  if(!aic3_find(m,"tok.weight")||!aic3_find(m,"pos.weight")||!aic3_find(m,"lnf.weight"))return -12;
  return 0;
}
void aic3_free(aic3_model*m){if(!m)return;
  for(int i=0;i<m->nt;i++)AIC3_FREE((void*)m->t[i].name);
  AIC3_FREE(m->x);AIC3_FREE(m->xn);AIC3_FREE(m->qkv);AIC3_FREE(m->att);
  AIC3_FREE(m->ff);AIC3_FREE(m->logits);AIC3_FREE(m->kcache);AIC3_FREE(m->vcache);
  memset(m,0,sizeof(*m));}
const aic3_tensor*aic3_find(const aic3_model*m,const char*name){
  for(int i=0;i<m->nt;i++)if(!strcmp(m->t[i].name,name))return &m->t[i];return 0;}
static float w(const aic3_tensor*t,size_t i){return t->q[i]*t->scale;}
static void ln(const aic3_model*m,const float*in,float*out,const char*wn,const char*bn){
  const aic3_tensor*W=aic3_find(m,wn),*B=aic3_find(m,bn);int d=m->d;
  float mu=0;for(int i=0;i<d;i++)mu+=in[i];mu/=d;
  float var=0;for(int i=0;i<d;i++){float z=in[i]-mu;var+=z*z;}var/=d;
  float inv=1.0f/sqrtf(var+1e-5f);
  for(int i=0;i<d;i++)out[i]=(in[i]-mu)*inv*(W?w(W,i):1.0f)+(B?w(B,i):0.0f);}
static void matvec(const aic3_tensor*T,const float*in,float*out,int rows,int cols){
  for(int r=0;r<rows;r++){float s=0;const int8_t*q=T->q+(size_t)r*cols;
    for(int c=0;c<cols;c++)s+=q[c]*in[c]; out[r]=s*T->scale;}}
static float gelu(float x){return 0.5f*x*(1.0f+tanhf(0.79788456f*(x+0.044715f*x*x*x)));}
int aic3_next(aic3_model*m,int token,int pos){
  if(!m||token<0||token>=m->vocab||pos<0||pos>=m->ctx)return -1;
  int d=m->d,hd=d/m->heads;
  const aic3_tensor*tok=aic3_find(m,"tok.weight"),*posw=aic3_find(m,"pos.weight");
  for(int i=0;i<d;i++)m->x[i]=w(tok,(size_t)token*d+i)+w(posw,(size_t)pos*d+i);
  char nm[64];
  for(int L=0;L<m->layers;L++){
    snprintf(nm,sizeof nm,"blocks.%d.ln1.weight",L); char nb[64];
    snprintf(nb,sizeof nb,"blocks.%d.ln1.bias",L); ln(m,m->x,m->xn,nm,nb);
    snprintf(nm,sizeof nm,"blocks.%d.qkv.weight",L);
    matvec(aic3_find(m,nm),m->xn,m->qkv,3*d,d);
    float*K=m->kcache+((size_t)L*m->ctx+pos)*d, *V=m->vcache+((size_t)L*m->ctx+pos)*d;
    memcpy(K,m->qkv+d,d*4); memcpy(V,m->qkv+2*d,d*4);
    memset(m->att,0,d*4);
    for(int h=0;h<m->heads;h++){
      float mx=-1e30f; float sc[4096]; if(pos+1>4096)return -2;
      for(int t=0;t<=pos;t++){float s=0;float*kt=m->kcache+((size_t)L*m->ctx+t)*d+h*hd;
        for(int i=0;i<hd;i++)s+=m->qkv[h*hd+i]*kt[i];
        sc[t]=s/sqrtf((float)hd); if(sc[t]>mx)mx=sc[t];}
      float sum=0; for(int t=0;t<=pos;t++){sc[t]=expf(sc[t]-mx);sum+=sc[t];}
      for(int t=0;t<=pos;t++){float a=sc[t]/sum;float*vt=m->vcache+((size_t)L*m->ctx+t)*d+h*hd;
        for(int i=0;i<hd;i++)m->att[h*hd+i]+=a*vt[i];}
    }
    snprintf(nm,sizeof nm,"blocks.%d.proj.weight",L);
    matvec(aic3_find(m,nm),m->att,m->xn,d,d);
    for(int i=0;i<d;i++)m->x[i]+=m->xn[i];
    snprintf(nm,sizeof nm,"blocks.%d.ln2.weight",L);
    snprintf(nb,sizeof nb,"blocks.%d.ln2.bias",L); ln(m,m->x,m->xn,nm,nb);
    snprintf(nm,sizeof nm,"blocks.%d.fc.weight",L);
    matvec(aic3_find(m,nm),m->xn,m->ff,m->ffn,d);
    for(int i=0;i<m->ffn;i++)m->ff[i]=gelu(m->ff[i]);
    snprintf(nm,sizeof nm,"blocks.%d.fc2.weight",L);
    matvec(aic3_find(m,nm),m->ff,m->xn,d,m->ffn);
    for(int i=0;i<d;i++)m->x[i]+=m->xn[i];
  }
  ln(m,m->x,m->xn,"lnf.weight","lnf.bias");
  matvec(tok,m->xn,m->logits,m->vocab,d); /* tied head */
  int best=0; for(int i=1;i<m->vocab;i++)if(m->logits[i]>m->logits[best])best=i;
  return best;
}
int aic3_generate(aic3_model*m,const uint8_t*prompt,int plen,uint8_t*out,int n){
  if(plen<1||plen+n>m->ctx)return -1;
  memcpy(out,prompt,plen); int nxt=0;
  for(int i=0;i<plen;i++)nxt=aic3_next(m,out[i],i);
  for(int i=0;i<n;i++){out[plen+i]=(uint8_t)nxt; if(i+1<n)nxt=aic3_next(m,nxt,plen+i);}
  return plen+n;
}
