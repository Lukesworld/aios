/* Compile as a single translation unit to exercise the actual CPU bus. */
#include "vcomputer.c"
#include <stdio.h>
#include <stdlib.h>
static void check(int ok,const char *name) {
  if(!ok){fprintf(stderr,"FAIL: %s\n",name);exit(1);}
}
int main(void) {
  const uint64_t value=UINT64_C(0xfedcba9887654321);
  vc_init(800,600);
  for(int width=1;width<=8;width*=2) {
    for(int offset=0;offset<8;offset++) {
      const uint64_t addr=0x1000u+(unsigned)offset;
      const uint64_t mask=width==8?UINT64_MAX:(UINT64_C(1)<<(width*8))-1;
      wr(addr,value,width);
      check(rd(addr,width)==(value&mask),"unaligned RAM round trip");
      for(int j=0;j<width;j++)check(ram[addr+j]==(uint8_t)(value>>(j*8)),"RAM little endian");
      wr(FB_ADDR+offset,value,width);
      check(rd(FB_ADDR+offset,width)==(value&mask),"unaligned framebuffer round trip");
      for(int j=0;j<width;j++)check(fb[offset+j]==(uint8_t)(value>>(j*8)),"framebuffer little endian");
    }
    wr(RAM_SIZE-width,value,width);
    check(rd(RAM_SIZE-width,width)==(value&(width==8?UINT64_MAX:(UINT64_C(1)<<(width*8))-1)),"RAM end boundary");
  }
  ram[0]=0x5a;
  wr(UINT64_MAX,0,8);
  check(ram[0]==0x5a&&rd(UINT64_MAX,8)==0,"overflowing address rejected");
  check(rd(0,0)==0&&rd(0,9)==0,"invalid widths rejected");
  wr(0,0,9);check(ram[0]==0x5a,"invalid write leaves RAM intact");
  /* Real guest instructions: MOV AX,0x8765; MOV [0x2000],AX; HLT. */
  const uint8_t code[]={0xb8,0x65,0x87,0xa3,0x00,0x20,0xf4};
  memcpy(ram+0x7c00,code,sizeof(code));
  check(vc_run(16)==STOP_HLT,"guest instruction execution");
  check(rd(0x2000,2)==0x8765,"guest memory write");
  puts("PASS: vCPU memory and instruction regressions");
  return 0;
}
