/* Native boot/bench harness: guest.img + state.img -> READY, fb proof, MIPS. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <time.h>
int vc_run(uint32_t); void vc_init(int,int);
uint8_t*vc_ram_ptr(void); uint8_t*vc_disk_ptr(void);
void vc_set_disk_len(uint32_t); uint32_t vc_disk_len(void);
uint8_t*vc_serial_ptr(void); uint32_t vc_serial_len(void);
uint8_t*vc_fb_ptr(void); int vc_fb_w(void); int vc_fb_h(void);
uint32_t vc_insns_lo(void); uint32_t vc_insns_hi(void);
int vc_mode(void); int vc_stop_reason(void); uint32_t vc_stop_op(void);
uint32_t vc_nic_tx(void); uint32_t vc_nic_rx(void);
static double now_s(void){ struct timespec ts; clock_gettime(CLOCK_MONOTONIC,&ts);
  return ts.tv_sec+ts.tv_nsec/1e9; }
static long slurp(const char*path,uint8_t*dst,long cap){
  FILE*f=fopen(path,"rb"); if(!f){perror(path);exit(1);}
  long n=fread(dst,1,cap,f); fclose(f); return n; }
int main(int argc,char**argv){
  const char*guest=argc>1?argv[1]:"../guest.img";
  const char*state=argc>2?argv[2]:"../state.img";
  int vw=argc>3?atoi(argv[3]):800, vh=argc>4?atoi(argv[4]):600;
  uint64_t cap=argc>5?strtoull(argv[5],0,10):600000000ULL;
  vc_init(vw,vh);
  long glen=slurp(guest,vc_ram_ptr()+0x7c00,1<<20);
  long dlen=slurp(state,vc_disk_ptr(),16<<20);
  vc_set_disk_len(dlen);
  printf("guest=%ld disk=%ld vesaMax=%dx%d\n",glen,dlen,vw,vh);
  double t0=now_s(); int reason=0; uint64_t total=0;
  const char*marker="READY";
  while(total<cap){
    reason=vc_run(5000000); total+=5000000;
    uint32_t sl=vc_serial_len();
    if(sl>=5&&memmem(vc_serial_ptr(),sl,marker,5))break;
    if(reason!=1)break;
  }
  double dt=now_s()-t0;
  uint64_t insns=((uint64_t)vc_insns_hi()<<32)|vc_insns_lo();
  uint32_t sl=vc_serial_len();
  int found=sl>=5&&memmem(vc_serial_ptr(),sl,marker,5)!=0;
  printf("reason=%d stop_op=0x%x mode=%d insns=%llu time=%.3fs MIPS=%.2f READY=%s\n",
    reason,vc_stop_op(),vc_mode(),(unsigned long long)insns,dt,
    dt>0?insns/dt/1e6:0,found?"yes":"NO");
  printf("nic tx=%u rx=%u serial_bytes=%u\n",vc_nic_tx(),vc_nic_rx(),sl);
  printf("--- serial tail ---\n%.*s\n--- end ---\n",
    sl>2000?2000:(int)sl,(char*)vc_serial_ptr()+(sl>2000?sl-2000:0));
  int w=vc_fb_w(),h=vc_fb_h(); uint8_t*fb=vc_fb_ptr();
  long nonblank=0; static uint8_t seen[1<<24];
  long colors=0;
  for(long i=0;i<(long)w*h;i++){
    uint32_t px; memcpy(&px,fb+i*4,4);
    if(px){ nonblank++; uint32_t c=px&0xFFFFFF;
      if(!seen[c]){seen[c]=1;colors++;} }
  }
  printf("fb %dx%d nonblank=%ld/%ld colors=%ld\n",w,h,nonblank,(long)w*h,colors);
  FILE*f=fopen("fb-proof.ppm","wb");
  if(f){ fprintf(f,"P6\n%d %d\n255\n",w,h);
    for(long i=0;i<(long)w*h;i++){ /* guest BGRX -> RGB */
      fputc(fb[i*4+2],f); fputc(fb[i*4+1],f); fputc(fb[i*4],f); }
    fclose(f); printf("wrote fb-proof.ppm\n"); }
  return found&&nonblank>0?0:2;
}
