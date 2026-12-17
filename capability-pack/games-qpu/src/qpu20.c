#include "qpu20.h"
gp_u64 qpu_buffer_bytes(int nqubits){
 if(nqubits<1||nqubits>QPU_MAX_QUBITS)return 0;
 return (gp_u64)sizeof(qpu_amp)<<(unsigned)nqubits;}
int qpu_init(qpu*q,qpu_amp*buf,int nqubits){
 if(!buf||nqubits<1||nqubits>QPU_MAX_QUBITS)return -1;
 q->amp=buf;q->nqubits=nqubits;q->n=1ULL<<(unsigned)nqubits;
 for(gp_u64 i=0;i<q->n;i++){buf[i].re=0;buf[i].im=0;}
 buf[0].re=1;q->sum_re=1;q->sum_im=0;return 0;}
static double dsqrt(double x){ /* Newton, freestanding (no libm) */
 if(x<=0)return 0; double r=x>1?x:1;
 for(int i=0;i<60;i++){double nr=0.5*(r+x/r);
  if(nr==r)break; r=nr;} return r;}
void qpu_h_all(qpu*q){
 double a=1.0/dsqrt((double)q->n);
 for(gp_u64 i=0;i<q->n;i++){q->amp[i].re=a;q->amp[i].im=0;}
 q->sum_re=a*(double)q->n;q->sum_im=0;}
void qpu_h(qpu*q,int qubit){
 const double s=0.70710678118654752440; /* 1/sqrt(2) */
 gp_u64 step=1ULL<<(unsigned)qubit;
 double sr=0,si=0;
 for(gp_u64 base=0;base<q->n;base+=step*2)
  for(gp_u64 i=0;i<step;i++){
   qpu_amp a=q->amp[base+i],b=q->amp[base+i+step];
   q->amp[base+i].re=(a.re+b.re)*s; q->amp[base+i].im=(a.im+b.im)*s;
   q->amp[base+i+step].re=(a.re-b.re)*s;
   q->amp[base+i+step].im=(a.im-b.im)*s;}
 for(gp_u64 i=0;i<q->n;i++){sr+=q->amp[i].re;si+=q->amp[i].im;}
 q->sum_re=sr;q->sum_im=si;}
void qpu_x(qpu*q,int qubit){
 gp_u64 step=1ULL<<(unsigned)qubit;
 for(gp_u64 base=0;base<q->n;base+=step*2)
  for(gp_u64 i=0;i<step;i++){
   qpu_amp t=q->amp[base+i];
   q->amp[base+i]=q->amp[base+i+step];q->amp[base+i+step]=t;}}
void qpu_oracle(qpu*q,gp_u64 marked){
 if(marked>=q->n)return;
 q->sum_re-=2*q->amp[marked].re;
 q->sum_im-=2*q->amp[marked].im;
 q->amp[marked].re=-q->amp[marked].re;
 q->amp[marked].im=-q->amp[marked].im;}
void qpu_diffusion(qpu*q){
 double mr=2*q->sum_re/(double)q->n, mi=2*q->sum_im/(double)q->n;
 for(gp_u64 i=0;i<q->n;i++){
  q->amp[i].re=mr-q->amp[i].re;
  q->amp[i].im=mi-q->amp[i].im;}
 /* sum is invariant under diffusion: 2N*mean - sum = sum */}
int qpu_grover_iters(gp_u64 n){
 double v=0.78539816339744830962*dsqrt((double)n); /* pi/4*sqrt(n) */
 return (int)(v+0.5);}
void qpu_grover(qpu*q,gp_u64 marked,int iters){
 if(iters<0)iters=qpu_grover_iters(q->n);
 qpu_h_all(q);
 for(int i=0;i<iters;i++){qpu_oracle(q,marked);qpu_diffusion(q);}}
double qpu_prob(const qpu*q,gp_u64 state){
 if(state>=q->n)return 0;
 double r=q->amp[state].re,i=q->amp[state].im; return r*r+i*i;}
gp_u64 qpu_argmax(const qpu*q){
 gp_u64 best=0;double bp=-1;
 for(gp_u64 i=0;i<q->n;i++){double p=qpu_prob(q,i);
  if(p>bp){bp=p;best=i;}}
 return best;}
gp_u64 qpu_measure(qpu*q,gp_u32*seed){
 double u=(double)(gp_rng(seed)>>8)/16777216.0, acc=0;
 for(gp_u64 i=0;i<q->n;i++){acc+=qpu_prob(q,i);
  if(u<acc)return i;}
 return q->n-1;}
void qpu_draw(gp_fb*f,int x,int y,int w,int h,const qpu*q,gp_u64 marked,
              const char*title){
 gp_rect(f,x,y,w,h,GP_RGB(16,10,34));
 gp_text(f,x+16,y+12,title,GP_RGB(196,181,253),3);
 /* aggregate probabilities into 64 bins for display */
 double bins[64]; for(int i=0;i<64;i++)bins[i]=0;
 gp_u64 per=q->n/64; if(!per)per=1;
 for(gp_u64 i=0;i<q->n;i++){gp_u64 b=i/per;if(b>63)b=63;
  bins[b]+=qpu_prob(q,i);}
 double mx=0;for(int i=0;i<64;i++)if(bins[i]>mx)mx=bins[i];
 if(mx<=0)mx=1;
 int gx=x+16,gy=y+56,gw=w-32,gh=h-140,bw=gw/64;
 gp_rect(f,gx,gy,gw,gh,GP_RGB(24,16,48));
 gp_u64 mb=marked/per; if(mb>63)mb=63;
 for(int i=0;i<64;i++){
  int bh=(int)(bins[i]/mx*(gh-30)); if(bh<2)bh=2;
  gp_rect(f,gx+i*bw+1,gy+gh-24-bh,bw-2,bh,
          (gp_u64)i==mb?GP_RGB(167,139,250):GP_RGB(71,85,140));}
 gp_text(f,gx,gy+gh-16,"PROBABILITY BY STATE BIN (64 BINS)",
         GP_RGB(148,140,190),2);
 char buf[96];int o=0;const char*pre="MARKED 0X";
 while(pre[o]){buf[o]=pre[o];o++;}
 char hx[16];gp_u32hex(hx,(gp_u32)marked,5);
 for(int i=0;hx[i];i++)buf[o++]=hx[i];
 const char*mid="  P=";for(int i=0;mid[i];i++)buf[o++]=mid[i];
 int pct=(int)(qpu_prob(q,marked)*10000.0+0.5);
 char num[16];gp_itoa(num,pct/100);
 for(int i=0;num[i];i++)buf[o++]=num[i];
 buf[o++]='.';buf[o++]=(char)('0'+(pct/10)%10);
 buf[o++]=(char)('0'+pct%10);buf[o++]='%';buf[o]=0;
 gp_text(f,x+16,y+h-40,buf,GP_RGB(221,214,254),3);}
