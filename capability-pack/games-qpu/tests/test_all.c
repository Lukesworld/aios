/* Host tests for games-qpu pack. Exit 0 = all pass. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include "../src/snake.h"
#include "../src/calc.h"
#include "../src/paint.h"
#include "../src/synth.h"
#include "../src/qpu20.h"
static int fails=0,total=0;
#define CHECK(name,cond) do{total++; \
 if(cond)printf("PASS %s\n",name); \
 else{printf("FAIL %s (line %d)\n",name,__LINE__);fails++;}}while(0)
static int calc_is(const char*e,const char*want){
 gp_i64 v; if(calc_eval(e,&v)!=CALC_OK)return 0;
 char buf[40];calc_format(buf,sizeof buf,v);
 if(strcmp(buf,want))printf("  calc %s = %s want %s\n",e,buf,want);
 return !strcmp(buf,want);}
static double zero_cross_freq(const gp_i32*pcm,int n,int sr){
 int cross=0; for(int i=1;i<n;i++)
  if((pcm[i-1]<0&&pcm[i]>=0)||(pcm[i-1]>=0&&pcm[i]<0))cross++;
 return cross/2.0*sr/n;}
int main(void){
 /* ---- Snake ---- */
 snake s; snake_init(&s,42);
 CHECK("snake init len3 alive score0",s.len==3&&s.alive&&s.score==0);
 snake s2; snake_init(&s2,42);
 CHECK("snake deterministic seed food",
       s.food_x==s2.food_x&&s.food_y==s2.food_y);
 int hx=s.x[0];
 CHECK("snake step moves",snake_step(&s)==SNAKE_OK&&s.x[0]==hx+1);
 snake_set_dir(&s,-1,0); snake_step(&s);
 CHECK("snake reverse rejected",s.dir_x==1);
 /* eat: put food directly ahead */
 s.food_x=s.x[0]+1; s.food_y=s.y[0];
 int len0=s.len,score0=s.score;
 int ev=snake_step(&s);
 CHECK("snake eats grows scores",ev==SNAKE_ATE&&s.len==len0+1&&
       s.score==score0+10);
 int food_on=0; for(int i=0;i<s.len;i++)
  if(s.x[i]==s.food_x&&s.y[i]==s.food_y)food_on=1;
 CHECK("snake new food not on body",!food_on&&s.food_x>=0);
 /* wall death */
 snake w; snake_init(&w,7); w.x[0]=SNAKE_W-1;w.y[0]=0;
 w.dir_x=1;w.dir_y=0;w.pend_x=1;w.pend_y=0;w.food_x=0;w.food_y=0;
 CHECK("snake dies on wall",snake_step(&w)==SNAKE_DEAD&&!w.alive);
 /* self death: head moves into own body (not tail) */
 snake b; snake_init(&b,7); b.len=5;
 b.x[0]=5;b.y[0]=5;b.x[1]=5;b.y[1]=6;b.x[2]=6;b.y[2]=6;
 b.x[3]=6;b.y[3]=5;b.x[4]=6;b.y[4]=4;
 b.dir_x=1;b.dir_y=0;b.pend_x=1;b.pend_y=0;b.food_x=0;b.food_y=0;
 CHECK("snake dies on self",snake_step(&b)==SNAKE_DEAD&&!b.alive);
 /* ---- Calculator ---- */
 CHECK("calc precedence",calc_is("2+3*4","14"));
 CHECK("calc parens",calc_is("(2+3)*4","20"));
 CHECK("calc division",calc_is("10/4","2.5"));
 CHECK("calc third",calc_is("1/3","0.333333"));
 CHECK("calc power",calc_is("2^10","1024"));
 CHECK("calc neg power",calc_is("2^-2","0.25"));
 CHECK("calc sqrt",calc_is("sqrt(144)+3*7^2","159"));
 CHECK("calc sqrt2",calc_is("sqrt(2)","1.414213"));
 CHECK("calc unary",calc_is("-3+ +5","2"));
 CHECK("calc modulo",calc_is("17%5","2"));
 CHECK("calc minmax abs",calc_is("max(3,9)+abs(-4)+min(2,8)","15"));
 CHECK("calc pi",calc_is("pi","3.141593"));
 CHECK("calc decimal",calc_is("0.1+0.2","0.3"));
 CHECK("calc big",calc_is("123456*1000","123456000"));
 gp_i64 v;
 CHECK("calc div0 error",calc_eval("1/0",&v)==CALC_ERR_DIV0);
 CHECK("calc syntax error",calc_eval("2+*3",&v)==CALC_ERR_SYNTAX);
 CHECK("calc trailing junk",calc_eval("2 3",&v)==CALC_ERR_SYNTAX);
 CHECK("calc domain error",calc_eval("sqrt(-1)",&v)==CALC_ERR_DOMAIN);
 calc_ui cu; calc_ui_init(&cu);
 const char*keys="12+30="; for(int i=0;keys[i];i++)calc_ui_key(&cu,keys[i]);
 CHECK("calc UI keys",!strcmp(cu.result,"42"));
 calc_ui_key(&cu,'C'); CHECK("calc UI clear",cu.expr[0]==0);
 /* ---- Paint ---- */
 static paint p; paint_init(&p);
 p.color=2;p.brush=0;paint_dot(&p,10,10);
 CHECK("paint pixel set",paint_pixel(&p,10,10)==paint_palette[2]);
 CHECK("paint neighbour untouched",
       paint_pixel(&p,11,10)==paint_palette[1]);
 p.color=7;p.brush=1;paint_stroke(&p,0,0,20,0);
 CHECK("paint stroke",paint_pixel(&p,15,0)==paint_palette[7]);
 paint_init(&p); p.color=5;p.tool=1;paint_fill(&p,0,0);
 int filled=1; for(int i=0;i<PAINT_W*PAINT_H;i++)
  if(p.canvas[i]!=paint_palette[5])filled=0;
 CHECK("paint flood fill whole canvas",filled);
 paint_demo(&p);
 int colors=0; for(int c=0;c<PAINT_COLORS;c++){
  int found=0; for(int i=0;i<PAINT_W*PAINT_H;i++)
   if(p.canvas[i]==paint_palette[c])found=1;
  colors+=found;}
 CHECK("paint demo uses >=6 colors",colors>=6);
 /* ---- Synth ---- */
 CHECK("synth A4 freq",synth_note_freq_x100(69)==44000);
 CHECK("synth C4 freq",synth_note_freq_x100(60)==26163);
 CHECK("synth PIT divisor A4 ~2711",
       synth_pit_divisor(69)>2700&&synth_pit_divisor(69)<2725);
 int sr=44100; gp_i32*pcm=malloc((size_t)sr*sizeof(gp_i32));
 int n=synth_tone(pcm,sr,sr,69,SYNTH_SINE);
 double f=zero_cross_freq(pcm,n,sr);
 printf("  sine A4 measured %.1f Hz\n",f);
 CHECK("synth sine A4 ~440Hz",f>430&&f<450);
 n=synth_tone(pcm,sr,sr,69,SYNTH_SQUARE);
 f=zero_cross_freq(pcm,n,sr);
 printf("  square A4 measured %.1f Hz\n",f);
 CHECK("synth square A4 ~440Hz",f>430&&f<450);
 synth sy; synth_init_demo(&sy);
 n=synth_render(&sy,pcm,sr,sr);
 CHECK("synth render nonzero",n>0);
 int peak=0; for(int i=0;i<n;i++){int a=abs(pcm[i]);if(a>peak)peak=a;}
 CHECK("synth peak sane",peak>5000&&peak<=32767);
 gp_u8 hdr[44]; synth_wav_header(hdr,sr,n);
 CHECK("synth WAV header",!memcmp(hdr,"RIFF",4)&&!memcmp(hdr+8,"WAVE",4)&&
       !memcmp(hdr+36,"data",4)&&hdr[22]==1&&hdr[34]==16);
 unsigned data_sz=hdr[40]|hdr[41]<<8|hdr[42]<<16|(unsigned)hdr[43]<<24;
 CHECK("synth WAV data size",data_sz==(unsigned)n*2);
 free(pcm);
 /* ---- QPU ---- */
 CHECK("qpu buffer bytes 20q=16MiB",qpu_buffer_bytes(20)==16u*1024*1024);
 CHECK("qpu buffer bytes 12q=64KiB",qpu_buffer_bytes(12)==64u*1024);
 CHECK("qpu rejects 21q",qpu_buffer_bytes(21)==0);
 struct{int q;unsigned long long marked;} cases[3]=
  {{4,0xA},{8,0xA5},{12,0xA5A}};
 for(int i=0;i<3;i++){
  qpu_amp*buf=malloc((size_t)qpu_buffer_bytes(cases[i].q));
  qpu q; qpu_init(&q,buf,cases[i].q);
  qpu_grover(&q,cases[i].marked,-1);
  double pr=qpu_prob(&q,cases[i].marked);
  char name[64];snprintf(name,sizeof name,
   "qpu grover N=%d p>0.90 (p=%.4f)",1<<cases[i].q,pr);
  CHECK(name,pr>0.90&&qpu_argmax(&q)==cases[i].marked);
  double tot=0; for(gp_u64 k=0;k<q.n;k++)tot+=qpu_prob(&q,k);
  snprintf(name,sizeof name,"qpu N=%d norm=1 (%.6f)",1<<cases[i].q,tot);
  CHECK(name,fabs(tot-1.0)<1e-9);
  gp_u32 seed=12345; int hits=0;
  for(int sh=0;sh<200;sh++)if(qpu_measure(&q,&seed)==cases[i].marked)hits++;
  snprintf(name,sizeof name,"qpu N=%d measure hits %d/200",1<<cases[i].q,hits);
  CHECK(name,hits>180);
  free(buf);}
 /* H gate sanity: H|0> then H again = |0> */
 {qpu_amp buf[2];qpu q;qpu_init(&q,buf,1);
  qpu_h(&q,0); double p0=qpu_prob(&q,0);
  qpu_h(&q,0); double p0b=qpu_prob(&q,0);
  CHECK("qpu H gate",fabs(p0-0.5)<1e-12&&fabs(p0b-1.0)<1e-12);}
 printf("RESULT %d/%d passed, %d failed\n",total-fails,total,fails);
 return fails?1:0;}
