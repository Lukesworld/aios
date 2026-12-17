#include "synth.h"
const gp_u32 synth_freq_x100[25]={
 26163,27718,29366,31113,32963,34923,36999,39200,41530,44000,46616,49388,
 52325,55437,58733,62225,65926,69846,73999,78399,83061,88000,93233,98777,
 104650};
gp_u32 synth_note_freq_x100(int midi){
 if(midi<60||midi>84)return 0; return synth_freq_x100[midi-60];}
gp_u32 synth_pit_divisor(int midi){
 gp_u32 f=synth_note_freq_x100(midi); if(!f)return 0;
 return (1193182u*100u)/f;}
/* sine approx: phase 0..65535 -> -32767..32767 (parabolic, <1% THD-ish) */
static gp_i32 sine16(gp_u32 phase){
 gp_i32 x=(gp_i32)(phase&0xFFFF);
 if(x<32768){ /* 0..pi: 4*t*(1-t) shape scaled */
  gp_i64 t=x; return (gp_i32)(4*t*(32768-t)/32768);}
 gp_i64 t=x-32768; return -(gp_i32)(4*t*(32768-t)/32768);}
int synth_tone(gp_i32*out,int n,int sample_rate,int midi,int wave){
 gp_u32 f100=synth_note_freq_x100(midi); if(!f100||n<=0)return 0;
 /* phase increment per sample, 16.16 fixed point of cycles */
 gp_u64 inc=((gp_u64)f100<<16)/(100u*(gp_u32)sample_rate);
 gp_u32 phase=0;
 for(int i=0;i<n;i++){
  gp_i32 v;
  if(wave==SYNTH_SQUARE)v=(phase&0x8000)?-20000:20000;
  else if(wave==SYNTH_TRI){
   gp_i32 p=(gp_i32)(phase&0xFFFF);
   v=p<32768? (p*40000/32768-20000) : (60000-p*40000/32768)-20000;}
  else v=sine16(phase)*20000/32767;
  /* short attack + decay envelope to avoid clicks */
  gp_i64 env=32767;
  if(i<256)env=env*i/256;
  int tail=n-i; if(tail<1024)env=env*tail/1024;
  out[i]=(gp_i32)(v*env/32767);
  phase+=(gp_u32)inc;}
 return n;}
void synth_init_demo(synth*s){
 static const gp_i32 tune[SYNTH_STEPS]=
  {72,0,76,79, 81,79,76,74, 72,0,74,76, 74,0,72,0};
 s->bpm=132; s->playing=5;
 for(int i=0;i<SYNTH_STEPS;i++){
  s->steps[i].midi=tune[i];
  s->steps[i].wave=(gp_u8)(i%4==3?SYNTH_SQUARE:SYNTH_SINE);
  s->steps[i].len=1;}}
int synth_render(const synth*s,gp_i32*out,int max_samples,int sample_rate){
 int step_samples=sample_rate*60/(s->bpm*2); /* 8th note */
 int total=0;
 for(int i=0;i<SYNTH_STEPS;i++){
  int n=step_samples*s->steps[i].len;
  if(total+n>max_samples)n=max_samples-total;
  if(n<=0)break;
  if(s->steps[i].midi)
   synth_tone(out+total,n,sample_rate,s->steps[i].midi,s->steps[i].wave);
  else for(int k=0;k<n;k++)out[total+k]=0;
  total+=n;}
 return total;}
static void put32(gp_u8*o,gp_u32 v){
 o[0]=(gp_u8)v;o[1]=(gp_u8)(v>>8);o[2]=(gp_u8)(v>>16);o[3]=(gp_u8)(v>>24);}
static void put16(gp_u8*o,gp_u32 v){o[0]=(gp_u8)v;o[1]=(gp_u8)(v>>8);}
int synth_wav_header(gp_u8 o[44],int sample_rate,int n_samples){
 gp_u32 data=(gp_u32)n_samples*2;
 o[0]='R';o[1]='I';o[2]='F';o[3]='F';put32(o+4,36+data);
 o[8]='W';o[9]='A';o[10]='V';o[11]='E';
 o[12]='f';o[13]='m';o[14]='t';o[15]=' ';put32(o+16,16);
 put16(o+20,1);put16(o+22,1);                    /* PCM, mono */
 put32(o+24,(gp_u32)sample_rate);put32(o+28,(gp_u32)sample_rate*2);
 put16(o+32,2);put16(o+34,16);                   /* block align, bits */
 o[36]='d';o[37]='a';o[38]='t';o[39]='a';put32(o+40,data);
 return 44;}
void synth_draw(gp_fb*f,int x,int y,int w,int h,const synth*s){
 gp_rect(f,x,y,w,h,GP_RGB(26,16,10));
 gp_text(f,x+16,y+12,"MUSIC SYNTH",GP_RGB(253,186,116),3);
 char buf[32];const char*pre="BPM ";int o=0;
 while(pre[o]){buf[o]=pre[o];o++;}
 char num[16];gp_itoa(num,s->bpm);
 for(int i=0;num[i];i++)buf[o++]=num[i];
 const char*post="  SINE+SQUARE";for(int i=0;post[i];i++)buf[o++]=post[i];
 buf[o]=0;
 gp_text(f,x+w-16-gp_text_w(buf,2),y+16,buf,GP_RGB(254,215,170),2);
 /* step grid: rows = pitch 84..72, cols = 16 steps */
 int gx=x+16,gy=y+52,gw=w-32,gh=h-180;
 int cw=gw/SYNTH_STEPS, rows=13, ch=gh/rows;
 gp_rect(f,gx,gy,cw*SYNTH_STEPS,ch*rows,GP_RGB(36,24,14));
 for(int i=0;i<SYNTH_STEPS;i++){
  int bx=gx+i*cw;
  if(i==s->playing)gp_rect(f,bx,gy,cw,ch*rows,GP_RGB(88,52,18));
  gp_rect(f,bx,gy,1,ch*rows,GP_RGB(70,48,26));
  int midi=s->steps[i].midi;
  if(midi){int row=84-midi; if(row<0)row=0; if(row>=rows)row=rows-1;
   gp_rect(f,bx+3,gy+row*ch+3,cw-6,ch-6,
     s->steps[i].wave==SYNTH_SQUARE?GP_RGB(249,115,22):GP_RGB(251,191,36));}}
 for(int r=0;r<=rows;r++)gp_rect(f,gx,gy+r*ch,cw*SYNTH_STEPS,1,GP_RGB(70,48,26));
 /* waveform preview of current note */
 int wy=gy+ch*rows+18,wh=h-(wy-y)-16;
 gp_rect(f,gx,wy,gw,wh,GP_RGB(20,12,6));
 gp_rect(f,gx,wy+wh/2,gw,1,GP_RGB(120,80,40));
 int midi=s->playing>=0?s->steps[s->playing].midi:72;
 if(!midi)midi=72;
 gp_u32 f100=synth_note_freq_x100(midi);
 gp_u64 inc=((gp_u64)f100<<16)/(100u*44100u); gp_u32 phase=0;
 int prev=wy+wh/2;
 for(int i=0;i<gw;i++){
  gp_i32 v=s->steps[s->playing>=0?s->playing:0].wave==SYNTH_SQUARE?
    ((phase&0x8000)?-1:1)*(wh/2-6):sine16(phase)*(wh/2-6)/32767;
  int yy=wy+wh/2-(int)v;
  gp_line(f,gx+i-1,prev,gx+i,yy,GP_RGB(251,191,36),2);
  prev=yy; phase+=(gp_u32)inc*2; /* zoom: 2 samples per pixel */}}
