#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "elf_loader.h"
#include "sched.h"
static int fails=0;
#define CHECK(c,m) do{printf("%s %s\n",(c)?"PASS":"FAIL",m);if(!(c))fails++;}while(0)
int main(int argc,char**argv){
  /* ELF: parse a real host ELF64 binary */
  FILE*f=fopen(argv[1],"rb"); if(!f){perror("open");return 2;}
  fseek(f,0,SEEK_END); long n=ftell(f); fseek(f,0,SEEK_SET);
  u8*img=malloc(n); if(fread(img,1,n,f)!=(size_t)n) return 2; fclose(f);
  struct elf_image e; int rc=elf_parse(img,n,&e);
  printf("elf rc=%d entry=0x%lx segments=%d base=0x%lx end=0x%lx\n",rc,e.entry,e.nsegments,e.load_base,e.load_end);
  CHECK(rc==ELF_OK,"real ELF64 parses");
  CHECK(e.nsegments>=1,"segments found");
  u64 span=e.load_end-e.load_base;
  u8*mem=calloc(1,span+4096);
  rc=elf_load(img,n,mem,span+4096,e.load_base,&e);
  CHECK(rc==ELF_OK,"segments loaded into user buffer");
  CHECK(mem[e.entry-e.load_base]!=0,"entry byte present in loaded image");
  /* corrupt magic rejected */
  img[1]='X'; CHECK(elf_parse(img,n,&e)==ELF_E_MAGIC,"bad magic rejected"); img[1]='E';
  /* W^X: flip a PT_LOAD flags to RWX in a copy */
  u8*img2=malloc(n); memcpy(img2,img,n);
  u64 phoff=*(u64*)(img2+32); u16 phnum=*(u16*)(img2+56), phsz=*(u16*)(img2+54);
  for(int i=0;i<phnum;i++){u8*ph=img2+phoff+i*phsz; if(*(u32*)ph==1){*(u32*)(ph+4)=7;break;}}
  CHECK(elf_parse(img2,n,&e)==ELF_E_WX,"W+X segment rejected");
  /* Scheduler fairness + block/wake */
  struct sched s; sched_init(&s);
  int a=sched_spawn(&s,"alpha",CAP_CONSOLE,4);
  int b=sched_spawn(&s,"beta",CAP_CONSOLE|CAP_AI,4);
  int c=sched_spawn(&s,"gamma",0,4);
  CHECK(a>=0&&b>=0&&c>=0,"spawn 3 tasks");
  for(int i=0;i<300;i++) sched_tick(&s);
  printf("ticks alpha=%lu beta=%lu gamma=%lu\n",s.tasks[a].ticks_run,s.tasks[b].ticks_run,s.tasks[c].ticks_run);
  CHECK(s.tasks[a].ticks_run>50&&s.tasks[b].ticks_run>50&&s.tasks[c].ticks_run>50,"round-robin fairness");
  sched_block(&s,a,s.tick+50);
  u64 before=s.tasks[a].ticks_run;
  for(int i=0;i<40;i++) sched_tick(&s);
  CHECK(s.tasks[a].ticks_run==before,"blocked task does not run");
  for(int i=0;i<60;i++) sched_tick(&s);
  CHECK(s.tasks[a].ticks_run>before,"task wakes and runs");
  sched_exit(&s,b);
  CHECK(sched_tick(&s)!=b,"exited task never scheduled");
  /* Syscall capability gates */
  CHECK(syscall_allowed(&s,a,SYS_WRITE)==1,"console cap allows write");
  CHECK(syscall_allowed(&s,a,SYS_AI_ASK)==0,"no AI cap denies ai_ask");
  CHECK(syscall_allowed(&s,c,SYS_WRITE)==0,"no caps denies write");
  CHECK(syscall_allowed(&s,a,999)==0,"invalid syscall denied");
  CHECK(syscall_allowed(&s,a,SYS_GETPID)==1,"getpid needs no cap");
  printf(fails?"RESULT FAIL %d\n":"RESULT ALL PASS\n",fails);
  return fails?1:0;
}
