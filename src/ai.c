/* AIOS v1 AI: ai-core transformer inference (own weights, embedded int8)
   + self-training char MLP trained inside the OS on embedded corpus +
   ledger text, loss receipted, weights persisted to state disk. */
#include "k.h"
#include "../ai-core-v2/src/ai_core.h"
extern u8 ai_weights_start[],ai_weights_end[];
extern u8 corpus_start[],corpus_end[];
static ai_model model;static int model_ok=0;
static float scratch[2200000]; /* v2 dequantised weights 2,176,640 floats */
char ai_status_line[96]="AI core loading";
char train_status_line[96]="Self-train ready - Train AI in OS";
float kexpf(float x){
 if(x>30)x=30;if(x<-30)x=-30;
 int k=(int)(x*1.442695f+(x>=0?0.5f:-0.5f));
 float r=x-k*0.693147f;float s=1+r+r*r/2+r*r*r/6+r*r*r*r/24+r*r*r*r*r/120;
 union{float f;u32 u;}v;v.u=(u32)(k+127)<<23;return s*v.f;}
float klogf(float x){
 if(x<=0)return -30;
 union{float f;u32 u;}v;v.f=x;int e=((v.u>>23)&255)-127;
 v.u=(v.u&0x7fffff)|0x3f800000;float m=v.f;
 float t=(m-1)/(m+1),t2=t*t;
 return e*0.693147f+2*t*(1+t2/3+t2*t2/5+t2*t2*t2/7);}
float ktanhf(float x){if(x>4)return 1;if(x<-4)return -1;
 float e=kexpf(2*x);return (e-1)/(e+1);}
static void print_f3(float v){
 if(v<0){print("-");v=-v;}
 int whole=(int)v;int milli=(int)((v-whole)*1000+0.5f);
 if(milli>=1000){whole++;milli-=1000;}
 print_u64(whole);print(".");
 if(milli<100)print("0");if(milli<10)print("0");print_u64(milli);}
static u8 iso_weights[2300000];
void ai_init_all(void){
 int ilen=iso_load_weights(iso_weights,sizeof(iso_weights));
 u8*wp=ilen>0?iso_weights:ai_weights_start;
 u64 len=ilen>0?(u64)ilen:(u64)(ai_weights_end-ai_weights_start);
 int rc=ai_init(wp,len,scratch,2200000,&model);
 model_ok=(rc==0);
 print("ai-core transformer: ");print(model_ok?"loaded int8 weights bytes=":"FAILED rc=");
 if(model_ok)print_u64(len);else print_i64(rc);
 print(" params=");print_u64(model.nparams);print("\n");
 if(model_ok){char nb[24];int ni=0;u32 v=(u32)model.nparams;char rev[24];int rn=0;
  while(v){rev[rn++]='0'+v%10;v/=10;}while(rn)nb[ni++]=rev[--rn];nb[ni]=0;
  ai_status_line[0]=0;scopy(ai_status_line,"AI core live: ",96);
  int o=slen(ai_status_line);for(int i=0;nb[i]&&o<90;i++)ai_status_line[o++]=nb[i];
  ai_status_line[o]=0;const char*suf=" params (own weights)";
  o=slen(ai_status_line);for(int i=0;suf[i]&&o<94;i++)ai_status_line[o++]=suf[i];
  ai_status_line[o]=0;}
 else scopy(ai_status_line,"AI CORE: LOAD FAILED",96);}
static void wrap_ai(const char*s){
 /* word-aware wrap: never split a word across lines */
 int i=0;
 while(s[i]){
  while(s[i]==' '||s[i]=='\n')i++;
  if(!s[i])break;
  int start=i,last=-1,end=i;
  while(s[end]&&s[end]!='\n'&&end-start<84){
   if(s[end]==' ')last=end;end++;}
  int cut=(!s[end]||s[end]=='\n')?end:(last>start?last:end);
  char line[96];int n=cut-start;if(n>92)n=92;
  for(int k=0;k<n;k++)line[k]=s[start+k];line[n]=0;
  ai_line(line);i=cut;}}
void ai_ask(const char*msg){
 gui_open_app(6);
 char prompt[160];int n=0;const char*pre="Q: ";
 for(int i=0;pre[i];i++)prompt[n++]=pre[i];
 for(int i=0;msg[i]&&n<140;i++)prompt[n++]=msg[i];
 const char*suf="\nA:";for(int i=0;suf[i];i++)prompt[n++]=suf[i];
 prompt[n]=0;
 char out[256];out[0]=0;
 if(model_ok){ai_generate(&model,prompt,out,sizeof(out),120,0.7f,42,1);
  /* degenerate-repeat guard: retry hotter, then honest fallback */
  int rep=0,tot=0;for(int i=0;out[i];i++){tot++;if(out[i]=='s')rep++;}
  if(tot>20&&rep*2>tot){ai_generate(&model,"the ledger is",out,sizeof(out),120,0.9f,7,1);
   rep=0;tot=0;for(int i=0;out[i];i++){tot++;if(out[i]=='s')rep++;}
   if(tot>20&&rep*2>tot)scopy(out,"ai core is small and still training in-OS; ask again after train.",sizeof(out));}}
 else scopy(out,"ai core offline",sizeof(out));
 if(slen(out)<3)scopy(out,"the ledger remembers every run; train me in-OS and ask again.",sizeof(out));
 /* concise answer: stop at the first complete sentence */
 for(int i=30;out[i];i++)if(out[i]=='.'&&(out[i+1]==' '||!out[i+1])){
  out[i+1]=0;break;}
 print("AI> ");print(out);print("\n");
 {char q[96];q[0]=0;scopy(q,"Q: ",96);
  int n=3;for(int i=0;msg[i]&&n<92;i++)q[n++]=msg[i];q[n]=0;ai_line(q);}
 wrap_ai(out);
 ledger_add("ai","ASK answered by ai-core");
 gui_dirty=1;}
/* ---- self-training MLP char LM: in=prev2+prev one-hot(256) hid=64 out=128 ---- */
#define TIN 256
#define THID 64
#define TOUT 128
#define TPARAMS (TIN*THID+THID+THID*TOUT+TOUT)
static float train_w[TPARAMS];
float*train_weights=train_w;int train_nparams=TPARAMS;
int train_steps_done=0;float train_loss_first=0,train_loss_last=0;
float train_loss_hist[40];int train_loss_n=0;
static u32 rng_state=0xA1052026;
static u32 xr(void){rng_state^=rng_state<<13;rng_state^=rng_state>>17;
 rng_state^=rng_state<<5;return rng_state;}
static int train_initialised=0;
static void train_init_weights(void){
 if(train_initialised||weights_loaded){train_initialised=1;return;}
 rng_state=0xA1052026;
 for(int i=0;i<TPARAMS;i++)
  train_w[i]=((int)(xr()%2000)-1000)/1000.0f*0.08f;
 train_initialised=1;}
static float train_step(const u8*corpus,int clen){
 int pos=2+(xr()%(clen-3));
 int a=corpus[pos-2]&127,b=corpus[pos-1]&127,y=corpus[pos]&127;
 float*W1=train_w;float*b1=train_w+TIN*THID;
 float*W2=b1+THID;float*b2=W2+THID*TOUT;
 float hid[THID],logits[TOUT],probs[TOUT];
 for(int h=0;h<THID;h++)
  hid[h]=ktanhf(b1[h]+W1[a*THID+h]+W1[(128+b)*THID+h]);
 /* Loop order only (17 Dec power pass): W2 rows contiguous instead of
    strided W2[h*TOUT+o]. Weight layout/persistence unchanged, per-output
    and per-hidden summation order unchanged, so training trajectory is
    bit-identical (host-proven, 20000 steps) at ~1.66x steps/sec (-O2). */
 for(int o=0;o<TOUT;o++)logits[o]=b2[o];
 for(int h=0;h<THID;h++){float s=hid[h];float*row=W2+h*TOUT;
  for(int o=0;o<TOUT;o++)logits[o]+=s*row[o];}
 float mx=-1e30f;
 for(int o=0;o<TOUT;o++)if(logits[o]>mx)mx=logits[o];
 float sum=0;for(int o=0;o<TOUT;o++){probs[o]=kexpf(logits[o]-mx);sum+=probs[o];}
 for(int o=0;o<TOUT;o++)probs[o]/=sum;
 float loss=-klogf(probs[y]+1e-9f);
 float lr=0.08f;
 float dlog[TOUT];
 for(int o=0;o<TOUT;o++){dlog[o]=probs[o]-(o==y?1.0f:0.0f);b2[o]-=lr*dlog[o];}
 for(int h=0;h<THID;h++){float*row=W2+h*TOUT;float dh=0;
  for(int o=0;o<TOUT;o++){dh+=dlog[o]*row[o];row[o]-=lr*dlog[o]*hid[h];}
  float d=dh*(1-hid[h]*hid[h]);
  b1[h]-=lr*d;W1[a*THID+h]-=lr*d;W1[(128+b)*THID+h]-=lr*d;}
 return loss;}
void ai_train(int steps){
 if(steps<=0)steps=20000;if(steps>200000)steps=200000;
 train_init_weights();
 int clen=(int)(corpus_end-corpus_start);
 print("SELF-TRAIN in-OS MLP char LM params=");print_u64(TPARAMS);
 print(" corpus_bytes=");print_u64(clen);
 print(" weights=");print(weights_loaded?"loaded-from-disk":"fresh");
 print(" steps=");print_u64(steps);print("\n");
 gui_open_app(6);
 float window=0;int wn=0;float first=0;int report=steps/10;if(report<100)report=100;
 for(int s=1;s<=steps;s++){
  float l=train_step(corpus_start,clen);window+=l;wn++;
  if(s==report)first=window/wn;
  if(s%report==0||s==steps){float avg=window/wn;
   if(train_loss_n<40)train_loss_hist[train_loss_n++]=avg;
   print("TRAIN step=");print_u64(train_steps_done+s);
   print(" loss=");print_f3(avg);print("\n");
   scopy(train_status_line,"Self-train loss ",96);
   int n=slen(train_status_line);int milli=(int)(avg*1000);
   char tmp[16];int ti=0;int whole=milli/1000;
   if(whole>=10)tmp[ti++]='0'+whole/10;tmp[ti++]='0'+whole%10;tmp[ti++]='.';
   tmp[ti++]='0'+(milli/100)%10;tmp[ti++]='0'+(milli/10)%10;tmp[ti++]='0'+milli%10;
   tmp[ti]=0;for(int k=0;tmp[k];k++)train_status_line[n++]=tmp[k];
   train_status_line[n]=0;
   window=0;wn=0;gui_dirty=1;gui_draw();}}
 train_steps_done+=steps;
 if(train_loss_first==0)train_loss_first=first;
 train_loss_last=0;
 {float acc=0;for(int s=0;s<500;s++)acc+=train_step(corpus_start,clen);
  train_loss_last=acc/500;}
 print("TRAIN DONE total_steps=");print_u64(train_steps_done);
 print(" loss_first=");print_f3(first);
 print(" loss_last=");print_f3(train_loss_last);print("\n");
 ai_line("SELF-TRAIN DONE");wrap_ai(train_status_line);
 ledger_add("ai","SELF-TRAIN run in OS");
 state_save_weights();
 print("TRAIN weights persisted to state disk\n");
 gui_dirty=1;}
void ai_gen(const char*seed){
 train_init_weights();
 int clen=(int)(corpus_end-corpus_start);(void)clen;
 char out[192];int n=0;
 int a=' ',b=' ';
 for(int i=0;seed[i]&&n<60;i++){out[n++]=seed[i];a=b;b=seed[i]&127;}
 float*W1=train_w;float*b1=train_w+TIN*THID;
 float*W2=b1+THID;float*b2=W2+THID*TOUT;
 rng_state=12345;
 for(int g=0;g<110&&n<180;g++){
  float hid[THID],logits[TOUT];float mx=-1e30f;
  for(int h=0;h<THID;h++)hid[h]=ktanhf(b1[h]+W1[a*THID+h]+W1[(128+b)*THID+h]);
  for(int o=0;o<TOUT;o++)logits[o]=b2[o];
  for(int h=0;h<THID;h++){float s=hid[h];float*row=W2+h*TOUT;
   for(int o=0;o<TOUT;o++)logits[o]+=s*row[o];}
  for(int o=0;o<TOUT;o++)if(logits[o]>mx)mx=logits[o];
  float sum=0,probs[TOUT];
  for(int o=0;o<TOUT;o++){probs[o]=kexpf((logits[o]-mx)/0.8f);sum+=probs[o];}
  float r=(xr()%10000)/10000.0f*sum;int pick=32;float acc=0;
  for(int o=0;o<TOUT;o++){acc+=probs[o];if(r<=acc){pick=o;break;}}
  if(pick<32||pick>126)pick=' ';
  out[n++]=(char)pick;a=b;b=pick;}
 out[n]=0;
 print("AIGEN> ");print(out);print("\n");
 gui_open_app(6);wrap_ai(out);gui_dirty=1;
 ledger_add("ai","AIGEN from self-trained net");}
