/* Host framebuffer harness: renders each app window to PPM screenshots
   and the synth demo to WAV. Host-only (libc); app modules are freestanding. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "../src/snake.h"
#include "../src/calc.h"
#include "../src/paint.h"
#include "../src/synth.h"
#include "../src/qpu20.h"
#define W 800
#define H 600
static gp_u32 fb_px[W*H];
static gp_fb FB={fb_px,W,H,W};
static void chrome(const char*title){
 for(int i=0;i<W*H;i++)fb_px[i]=GP_RGB(10,12,26);
 for(int y=0;y<H;y++)for(int x=0;x<W;x++)
  fb_px[y*W+x]=GP_RGB(10+y/24,12+y/30,26+y/12);
 gp_rect(&FB,40,36,W-80,44,GP_RGB(30,36,58));
 gp_circle(&FB,66,58,8,GP_RGB(248,113,113));
 gp_circle(&FB,92,58,8,GP_RGB(251,191,36));
 gp_circle(&FB,118,58,8,GP_RGB(74,222,128));
 gp_text(&FB,146,50,title,GP_RGB(238,242,248),3);
 gp_frame(&FB,40,36,W-80,H-72,GP_RGB(70,84,120));}
static int write_ppm(const char*path){
 FILE*f=fopen(path,"wb"); if(!f){perror(path);return 1;}
 fprintf(f,"P6\n%d %d\n255\n",W,H);
 for(int i=0;i<W*H;i++){
  unsigned char rgb[3]={(unsigned char)(fb_px[i]>>16),
   (unsigned char)(fb_px[i]>>8),(unsigned char)fb_px[i]};
  fwrite(rgb,1,3,f);}
 fclose(f); printf("wrote %s\n",path); return 0;}
static void snake_demo(snake*s){
 snake_init(s,42);
 /* greedy seek-food autopilot, deterministic; avoids walls/self */
 for(int t=0;t<400&&s->alive;t++){
  static const int dirs[4][2]={{1,0},{-1,0},{0,1},{0,-1}};
  int best=-1,bestd=1<<30;
  for(int d=0;d<4;d++){
   if(dirs[d][0]==-s->dir_x&&dirs[d][1]==-s->dir_y)continue;
   int nx=s->x[0]+dirs[d][0],ny=s->y[0]+dirs[d][1];
   if(nx<0||ny<0||nx>=SNAKE_W||ny>=SNAKE_H)continue;
   int bad=0;
   for(int i=0;i<s->len-1;i++)if(s->x[i]==nx&&s->y[i]==ny)bad=1;
   if(bad)continue;
   int dist=abs(s->food_x-nx)+abs(s->food_y-ny);
   if(dist<bestd){bestd=dist;best=d;}}
  if(best<0)break;
  snake_set_dir(s,dirs[best][0],dirs[best][1]);
  snake_step(s);
  if(s->len>=14)break;}}
int main(int argc,char**argv){
 const char*outdir=argc>1?argv[1]:"screenshots";
 const char*audiodir=argc>2?argv[2]:"audio";
 char path[512]; int rc=0;
 snake s; snake_demo(&s);
 printf("snake demo len=%d score=%d alive=%d ticks=%d\n",
        s.len,s.score,s.alive,s.ticks);
 chrome("SNAKE"); snake_draw(&FB,56,96,W-112,H-148,&s);
 snprintf(path,sizeof path,"%s/snake.ppm",outdir); rc|=write_ppm(path);
 calc_ui cu; calc_ui_init(&cu);
 const char*keys="sqrt(144)+3*7^2=";
 /* type via key handler where possible; letters appended directly */
 for(int i=0;keys[i];i++)calc_ui_key(&cu,keys[i]);
 printf("calc demo expr=%s result=%s err=%d\n",cu.expr,cu.result,cu.err);
 chrome("CALCULATOR"); calc_draw(&FB,150,96,W-300,H-148,&cu);
 snprintf(path,sizeof path,"%s/calculator.ppm",outdir); rc|=write_ppm(path);
 static paint p; paint_demo(&p);
 chrome("PAINT"); paint_draw(&FB,56,96,W-112,H-148,&p);
 snprintf(path,sizeof path,"%s/paint.ppm",outdir); rc|=write_ppm(path);
 synth sy; synth_init_demo(&sy);
 chrome("MUSIC SYNTH"); synth_draw(&FB,56,96,W-112,H-148,&sy);
 snprintf(path,sizeof path,"%s/synth.ppm",outdir); rc|=write_ppm(path);
 /* WAV render */
 int sr=44100,cap=sr*8;
 gp_i32*pcm=malloc((size_t)cap*sizeof(gp_i32));
 int n=synth_render(&sy,pcm,cap,sr);
 snprintf(path,sizeof path,"%s/synth-demo.wav",audiodir);
 FILE*f=fopen(path,"wb"); if(!f){perror(path);return 1;}
 gp_u8 hdr[44]; synth_wav_header(hdr,sr,n); fwrite(hdr,1,44,f);
 for(int i=0;i<n;i++){short v=(short)pcm[i];fwrite(&v,2,1,f);}
 fclose(f); free(pcm);
 printf("wrote %s samples=%d duration=%.2fs\n",path,n,(double)n/sr);
 /* QPU screenshot: 12 qubits, N=4096 */
 qpu_amp*buf=malloc((size_t)qpu_buffer_bytes(12));
 qpu q; qpu_init(&q,buf,12); qpu_grover(&q,0xA5A,-1);
 printf("qpu12 grover marked=0xA5A p=%.4f argmax=0x%llx\n",
        qpu_prob(&q,0xA5A),(unsigned long long)qpu_argmax(&q));
 chrome("QPU-20 (12Q SHOWN)");
 qpu_draw(&FB,56,96,W-112,H-148,&q,0xA5A,"GROVER N=4096 12 QUBITS");
 snprintf(path,sizeof path,"%s/qpu20.ppm",outdir); rc|=write_ppm(path);
 free(buf);
 return rc;}
