/* aios-gui: direct-framebuffer GUI for AI Virtual Computer v1.
 * No X, no toolkit: draws to /dev/fb0 with a PSF console font.
 * Keys: [A] AI [G] GPU  [L] ledger verify  [T] terminal (exit to shell)
 *       [R] reboot      [P] programs list
 * If /dev/fb0 is absent it prints a text menu and exits 2 (honest fallback).
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <termios.h>
#include <sys/mman.h>
#include <sys/ioctl.h>
#include <linux/fb.h>

static unsigned char *fb; static int W,H,BPP,STRIDE;
static unsigned char *glyphs; static int GW,GH,NG;
static unsigned int rgb(int r,int g,int b){
  if(BPP==32) return (r<<16)|(g<<8)|b;
  if(BPP==16) return ((r>>3)<<11)|((g>>2)<<5)|(b>>3);
  return r;
}
static void px(int x,int y,unsigned int c){
  if(x<0||y<0||x>=W||y>=H) return;
  unsigned char *p=fb+y*STRIDE+x*(BPP/8);
  if(BPP==32){*(unsigned int*)p=c;} else if(BPP==16){*(unsigned short*)p=c;}
  else if(BPP==24){p[0]=c&255;p[1]=(c>>8)&255;p[2]=(c>>16)&255;}
}
static void rect(int x,int y,int w,int h,unsigned int c){
  for(int j=y;j<y+h;j++) for(int i=x;i<x+w;i++) px(i,j,c);
}
static void ch(int x,int y,char c,unsigned int fg,int scale){
  if(!glyphs) return;
  unsigned char *g=glyphs+(unsigned char)c*((GW+7)/8)*GH;
  for(int j=0;j<GH;j++) for(int i=0;i<GW;i++){
    int byte=g[j*((GW+7)/8)+i/8];
    if(byte&(0x80>>(i%8))) rect(x+i*scale,y+j*scale,scale,scale,fg);
  }
}
static void text(int x,int y,const char*s,unsigned int fg,int scale){
  for(;*s;s++){ if(*s=='\n'){y+=GH*scale+4;x=24;} else {ch(x,y,*s,fg,scale);x+=GW*scale+scale;} }
}
static int load_psf(const char*path){
  FILE*f=fopen(path,"rb"); if(!f) return -1;
  unsigned char hdr[32]; if(fread(hdr,1,32,f)!=32){fclose(f);return -1;}
  if(hdr[0]==0x36&&hdr[1]==0x04){ /* PSF1, 4-byte header */
    NG=(hdr[2]&1)?512:256; GH=hdr[3]; GW=8;
    fseek(f,4,SEEK_SET);
    glyphs=malloc(NG*GH); if(fread(glyphs,1,NG*GH,f)!=(size_t)(NG*GH)) return -1;
  } else if(hdr[0]==0x72&&hdr[1]==0xb5){ /* PSF2 */
    unsigned int *u=(unsigned int*)hdr;
    NG=u[4]; GH=u[6]; GW=u[7];
    fseek(f,u[3],SEEK_SET);
    glyphs=malloc(NG*((GW+7)/8)*GH); fread(glyphs,1,NG*((GW+7)/8)*GH,f);
  } else { fclose(f); return -1; }
  fclose(f); return 0;
}
static void draw(const char*status){
  rect(0,0,W,H,rgb(16,20,32));
  rect(0,0,W,64,rgb(28,42,72));
  text(24,14,"AIOS  -  Linux edition",rgb(120,220,255),2);
  text(24,84,"Standard Linux kernel - AIOS GUI / apps / AI userland",rgb(200,210,230),1);
  const char*items[]={"[A]  Ask built-in AI (own weights)","",
    "[L]  Verify memory ledger","",
    "[G]  GPU / display info    [P]  Programs","",
    "[T]  Terminal (shell)","",
    "[R]  Reboot",0};
  int y=130;
  for(int i=0;items[i];i++){ text(48,y,items[i],rgb(240,240,240),1); y+=GH+8; }
  rect(24,H-120,W-48,96,rgb(10,14,24));
  text(36,H-108,status,rgb(140,255,170),1);
}
static char *run_capture(const char*cmd){
  static char buf[4096]; buf[0]=0;
  FILE*p=popen(cmd,"r"); if(!p) return buf;
  size_t n=fread(buf,1,sizeof(buf)-1,p); buf[n]=0; pclose(p);
  for(size_t i=0;i<n;i++) if(buf[i]=='\t') buf[i]=' ';
  return buf;
}
int main(void){
  int fd=open("/dev/fb0",O_RDWR);
  if(fd<0){ printf("aios-gui: no /dev/fb0 (framebuffer unavailable)\n"
    "Text menu: run 'ai', 'ledger verify', 'ls /programs'\n"); return 2; }
  struct fb_var_screeninfo v; struct fb_fix_screeninfo fx;
  ioctl(fd,FBIOGET_VSCREENINFO,&v); ioctl(fd,FBIOGET_FSCREENINFO,&fx);
  W=v.xres; H=v.yres; BPP=v.bits_per_pixel; STRIDE=fx.line_length;
  fb=mmap(0,STRIDE*H,PROT_READ|PROT_WRITE,MAP_SHARED,fd,0);
  if(fb==MAP_FAILED){ perror("mmap fb"); return 2; }
  if(load_psf("/usr/share/font.psf")<0) fprintf(stderr,"no font, shapes only\n");
  struct termios oldt,newt; tcgetattr(0,&oldt); newt=oldt;
  newt.c_lflag&=~(ICANON|ECHO); tcsetattr(0,TCSANOW,&newt);
  draw("Ready. Press a key.");
  int quit=0;
  while(!quit){
    char c; if(read(0,&c,1)!=1) break;
    switch(c){
      case 'a': case 'A': draw(run_capture("echo '/explain' | ai /usr/share/aios/weights_int8.bin 2>&1 | head -8")); break;
      case 'g': case 'G': draw(run_capture("ls /dev/dri 2>/dev/null; cat /sys/class/drm/card0/device/vendor 2>/dev/null; echo fb:; cat /sys/class/graphics/fb0/name 2>/dev/null; echo GPU: virtio-gpu/bochs DRM via Linux")); break;
      case 'l': case 'L': draw(run_capture("ledger verify; ledger head")); break;
      case 'p': case 'P': draw(run_capture("ls -la /programs")); break;
      case 'r': case 'R': tcsetattr(0,TCSANOW,&oldt); execl("/bin/reboot","reboot",(char*)0); break;
      case 't': case 'T': case 27: quit=1; break;
      default: draw("Keys: A AI | G GPU | L ledger | P programs | T terminal | R reboot");
    }
  }
  tcsetattr(0,TCSANOW,&oldt);
  rect(0,0,W,H,rgb(0,0,0));
  printf("aios-gui exited to terminal.\n");
  return 0;
}
