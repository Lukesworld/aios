/* ai_core.c - see ai_core.h. Own exp/tanh/sqrt approximations, no libc. */
#include "ai_core.h"

static float ai_sqrtf(float x){ /* Newton from bit hack */
    if(x<=0) return 0;
    union{float f;uint32_t i;} u; u.f=x; u.i=(u.i>>1)+0x1fc00000u;
    float y=u.f; for(int i=0;i<4;i++) y=0.5f*(y+x/y); return y;
}
static float ai_expf(float x){
    if(x<-30) return 0;
    if(x>30) x=30;
    int k=(int)(x*1.4426950408889634f + (x>=0?0.5f:-0.5f));
    float r=x-(float)k*0.6931471805599453f;
    float p=1+r*(1+r*(0.5f+r*(0.16666667f+r*(0.041666668f+r*0.008333334f))));
    union{float f;uint32_t i;} u; u.i=(uint32_t)(k+127)<<23;
    return p*u.f;
}
static float ai_tanhf(float x){
    if(x>4) return 1;
    if(x<-4) return -1;
    float e=ai_expf(2*x); return (e-1)/(e+1);
}
static uint32_t rd32(const uint8_t*p){return (uint32_t)p[0]|((uint32_t)p[1]<<8)|((uint32_t)p[2]<<16)|((uint32_t)p[3]<<24);}

static int parse_hdr(const void*w,size_t len,int*is8,int*cfg){
    const uint8_t*p=(const uint8_t*)w;
    if(len<32) return -1;
    if(p[0]=='A'&&p[1]=='I'&&p[2]=='W'&&p[3]=='1') *is8=0;
    else if(p[0]=='A'&&p[1]=='I'&&p[2]=='Q'&&p[3]=='1') *is8=1;
    else return -2;
    if(rd32(p+4)!=1) return -3;
    for(int i=0;i<6;i++) cfg[i]=(int)rd32(p+8+4*i);
    /* cfg: vocab ctx d layers heads ffn */
    if(cfg[0]>AI_MAX_VOCAB||cfg[1]>AI_MAX_CTX||cfg[2]>AI_MAX_D||
       cfg[3]>AI_MAX_LAYERS||cfg[4]>AI_MAX_HEADS||cfg[5]>AI_MAX_FFN) return -4;
    if(cfg[0]<=0||cfg[1]<=0||cfg[2]<=0||cfg[3]<=0||cfg[4]<=0||cfg[5]<=0) return -5;
    if(cfg[2]%cfg[4]) return -6;
    return 0;
}
static int tensor_sizes(const int*cfg,int*sizes){
    int V=cfg[0],T=cfg[1],D=cfg[2],L=cfg[3],F=cfg[5],n=0;
    sizes[n++]=V*D; sizes[n++]=T*D;
    for(int i=0;i<L;i++){
        sizes[n++]=D; sizes[n++]=D; sizes[n++]=D*3*D; sizes[n++]=3*D;
        sizes[n++]=D*D; sizes[n++]=D; sizes[n++]=D; sizes[n++]=D;
        sizes[n++]=D*F; sizes[n++]=F; sizes[n++]=F*D; sizes[n++]=D;
    }
    sizes[n++]=D; sizes[n++]=D; sizes[n++]=D*V; sizes[n++]=V;
    return n;
}
size_t ai_scratch_floats(const void*w,size_t len){
    int is8,cfg[6]; if(parse_hdr(w,len,&is8,cfg)) return 0;
    int sizes[2+AI_MAX_LAYERS*12+4]; int n=tensor_sizes(cfg,sizes);
    size_t total=0; for(int i=0;i<n;i++) total+=(size_t)sizes[i];
    return total;
}
int ai_init(const void*w,size_t len,float*scratch,size_t scratch_floats,ai_model*out){
    int is8,cfg[6]; int rc=parse_hdr(w,len,&is8,cfg); if(rc) return rc;
    int sizes[2+AI_MAX_LAYERS*12+4]; int n=tensor_sizes(cfg,sizes);
    size_t total=0; for(int i=0;i<n;i++) total+=(size_t)sizes[i];
    if(scratch_floats<total) return -7;
    const uint8_t*p=(const uint8_t*)w+32; const uint8_t*end=(const uint8_t*)w+len;
    float*dst=scratch; const float*ptrs[2+AI_MAX_LAYERS*12+4];
    for(int i=0;i<n;i++){
        ptrs[i]=dst;
        if(is8){
            if(p+4+sizes[i]>end) return -8;
            union{float f;uint32_t u;} s; s.u=rd32(p); p+=4;
            for(int j=0;j<sizes[i];j++) dst[j]=(float)(int8_t)p[j]*s.f;
            p+=sizes[i];
        }else{
            if(p+4*(size_t)sizes[i]>end) return -8;
            for(int j=0;j<sizes[i];j++){union{float f;uint32_t u;} s;s.u=rd32(p+4*j);dst[j]=s.f;}
            p+=4*(size_t)sizes[i];
        }
        dst+=sizes[i];
    }
    out->vocab=cfg[0];out->ctx=cfg[1];out->d=cfg[2];out->layers=cfg[3];
    out->heads=cfg[4];out->ffn=cfg[5];out->nparams=(int)total;
    int i=0; out->tok=ptrs[i++]; out->pos=ptrs[i++];
    for(int l=0;l<cfg[3];l++){
        out->ln1w[l]=ptrs[i++];out->ln1b[l]=ptrs[i++];out->qkv[l]=ptrs[i++];
        out->qkbb[l]=ptrs[i++];out->proj[l]=ptrs[i++];out->projb[l]=ptrs[i++];
        out->ln2w[l]=ptrs[i++];out->ln2b[l]=ptrs[i++];out->mlp[l]=ptrs[i++];
        out->mlpb[l]=ptrs[i++];out->mlp2[l]=ptrs[i++];out->mlp2b[l]=ptrs[i++];
    }
    out->lnw=ptrs[i++];out->lnb=ptrs[i++];out->head=ptrs[i++];out->headb=ptrs[i++];
    return 0;
}
static void layernorm(const float*x,const float*w,const float*b,float*y,int D){
    float mu=0; for(int i=0;i<D;i++) mu+=x[i]; mu/=D;
    float var=0; for(int i=0;i<D;i++){float d=x[i]-mu;var+=d*d;} var/=D;
    float inv=1.0f/ai_sqrtf(var+1e-5f);
    for(int i=0;i<D;i++) y[i]=(x[i]-mu)*inv*w[i]+b[i];
}
static void matvec(const float*x,const float*W,const float*b,float*y,int in,int outn){
    for(int j=0;j<outn;j++){
        float s=b?b[j]:0;
        for(int i=0;i<in;i++) s+=x[i]*W[i*outn+j];
        y[j]=s;
    }
}
void ai_forward(const ai_model*m,const uint8_t*ctx,int n,float*logits){
    int D=m->d,H=m->heads,hd=D/H,T=n;
    if(T>m->ctx){ctx+=T-m->ctx;T=m->ctx;}
    static float x[AI_MAX_CTX*AI_MAX_D],h[AI_MAX_CTX*AI_MAX_D];
    static float qkv[AI_MAX_CTX*3*AI_MAX_D],attn[AI_MAX_CTX*AI_MAX_D];
    static float tmp[AI_MAX_CTX*AI_MAX_D],ff[AI_MAX_CTX*AI_MAX_FFN];
    static float scores[AI_MAX_CTX];
    for(int t=0;t<T;t++) for(int i=0;i<D;i++){
        uint8_t c=ctx[t]<(uint8_t)m->vocab?ctx[t]:(uint8_t)' ';
        x[t*D+i]=m->tok[c*D+i]+m->pos[t*D+i];
    }
    for(int l=0;l<m->layers;l++){
        for(int t=0;t<T;t++) layernorm(x+t*D,m->ln1w[l],m->ln1b[l],h+t*D,D);
        for(int t=0;t<T;t++) matvec(h+t*D,m->qkv[l],m->qkbb[l],qkv+t*3*D,D,3*D);
        for(int t=0;t<T;t++){
            for(int hd_i=0;hd_i<H;hd_i++){
                float mx=-1e30f;
                for(int s=0;s<=t;s++){
                    float sc=0;
                    for(int i=0;i<hd;i++)
                        sc+=qkv[t*3*D+hd_i*hd+i]*qkv[s*3*D+D+hd_i*hd+i];
                    sc/=ai_sqrtf((float)hd); scores[s]=sc; if(sc>mx)mx=sc;
                }
                float sum=0;
                for(int s=0;s<=t;s++){scores[s]=ai_expf(scores[s]-mx);sum+=scores[s];}
                for(int i=0;i<hd;i++){
                    float acc=0;
                    for(int s=0;s<=t;s++) acc+=scores[s]/sum*qkv[s*3*D+2*D+hd_i*hd+i];
                    attn[t*D+hd_i*hd+i]=acc;
                }
            }
        }
        for(int t=0;t<T;t++){
            matvec(attn+t*D,m->proj[l],m->projb[l],tmp+t*D,D,D);
            for(int i=0;i<D;i++) x[t*D+i]+=tmp[t*D+i];
        }
        for(int t=0;t<T;t++) layernorm(x+t*D,m->ln2w[l],m->ln2b[l],h+t*D,D);
        for(int t=0;t<T;t++){
            matvec(h+t*D,m->mlp[l],m->mlpb[l],ff+t*m->ffn,D,m->ffn);
            for(int i=0;i<m->ffn;i++) ff[t*m->ffn+i]=ai_tanhf(ff[t*m->ffn+i]);
            matvec(ff+t*m->ffn,m->mlp2[l],m->mlp2b[l],tmp+t*D,m->ffn,D);
            for(int i=0;i<D;i++) x[t*D+i]+=tmp[t*D+i];
        }
    }
    float last[AI_MAX_D];
    layernorm(x+(T-1)*D,m->lnw,m->lnb,last,D);
    matvec(last,m->head,m->headb,logits,D,m->vocab);
}
static uint32_t rng_next(uint32_t*s){*s^=*s<<13;*s^=*s>>17;*s^=*s<<5;return *s;}
int ai_generate(const ai_model*m,const char*prompt,char*out,size_t cap,
                int max_new,float temperature,uint32_t seed,int stop_blank_line){
    uint8_t ctx[AI_MAX_CTX]; int n=0;
    int plen=0; while(prompt[plen]) plen++;
    int start=plen>m->ctx?plen-m->ctx:0;
    for(int i=start;i<plen;i++) ctx[n++]=(uint8_t)prompt[i];
    if(n==0){ctx[n++]=(uint8_t)'\n';}
    uint32_t st=seed?seed:0x9e3779b9u;
    int written=0;
    for(int step=0;step<max_new;step++){
        float logits[AI_MAX_VOCAB];
        ai_forward(m,ctx,n,logits);
        int pick=0;
        if(temperature<=0){
            for(int i=1;i<m->vocab;i++) if(logits[i]>logits[pick]) pick=i;
        }else{
            float mx=logits[0];
            for(int i=1;i<m->vocab;i++) if(logits[i]>mx) mx=logits[i];
            float sum=0,probs[AI_MAX_VOCAB];
            for(int i=0;i<m->vocab;i++){probs[i]=ai_expf((logits[i]-mx)/temperature);sum+=probs[i];}
            float r=(rng_next(&st)>>8)*(1.0f/16777216.0f)*sum,acc=0;
            pick=m->vocab-1;
            for(int i=0;i<m->vocab;i++){acc+=probs[i];if(r<=acc){pick=i;break;}}
        }
        if((size_t)written+1>=cap) break;
        out[written++]=(char)pick;
        if(stop_blank_line&&written>=2&&out[written-1]=='\n'&&out[written-2]=='\n'){written-=2;break;}
        if(stop_blank_line&&written>=3&&out[written-3]=='\n'&&out[written-2]=='Q'&&out[written-1]==':'){written-=3;break;}
        if(stop_blank_line&&written>=6&&out[written-6]=='\n'&&out[written-5]=='u'&&out[written-4]=='s'&&out[written-3]=='e'&&out[written-2]=='r'&&out[written-1]==':'){written-=6;break;}
        if(n<m->ctx) ctx[n++]=(uint8_t)pick;
        else{for(int i=1;i<n;i++)ctx[i-1]=ctx[i];ctx[n-1]=(uint8_t)pick;}
    }
    if(cap) out[written< (int)cap?written:(int)cap-1]=0;
    return written;
}
