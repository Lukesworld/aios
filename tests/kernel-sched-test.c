#include "sched.h"
#include <assert.h>
#include <stdio.h>
int main(void){
  struct sched s;sched_init(&s);
  assert(sched_tick(&s)==-1);
  assert(!syscall_allowed(&s,0,SYS_GETPID));
  sched_block(&s,0,5);sched_exit(&s,0);assert(s.tasks[0].state==TASK_FREE);
  int a=sched_spawn(&s,"a",CAP_AI,1),b=sched_spawn(&s,"b",CAP_NET,1),c=sched_spawn(&s,"c",CAP_CONSOLE,1);
  assert(a==0&&b==1&&c==2);
  assert(sched_tick(&s)==a);assert(sched_tick(&s)==a);
  assert(s.tasks[a].ticks_run==1);
  s.tasks[a].rsp=123;s.tasks[a].cr3=456;
  sched_block(&s,a,s.tick+3);assert(s.current==-1&&!syscall_allowed(&s,a,SYS_AI_ASK));
  assert(s.tasks[a].caps==CAP_AI&&s.tasks[a].ticks_run==1&&s.tasks[a].rsp==123);
  assert(sched_tick(&s)==b);sched_exit(&s,b);assert(!syscall_allowed(&s,b,SYS_GETPID));
  assert(sched_tick(&s)==c);assert(sched_tick(&s)==c);
  assert(s.tasks[a].state==TASK_READY&&syscall_allowed(&s,a,SYS_AI_ASK));
  assert(!syscall_allowed(&s,a,SYS_NET_HTTP));assert(!syscall_allowed(&s,a,999));
  assert(sched_tick(&s)==a);sched_exit(&s,a);assert(s.tasks[a].ticks_run==1&&s.tasks[a].caps==0);
  assert(sched_spawn(&s,"reused",CAP_NET,99)==a);
  assert(s.tasks[a].rsp==0&&s.tasks[a].cr3==0&&s.tasks[a].ticks_run==0&&s.tasks[a].priority==8);
  sched_init(&s);s.tick=~0UL-1;a=sched_spawn(&s,"wrap",CAP_AI,1);sched_block(&s,a,1);
  assert(sched_tick(&s)==-1);assert(sched_tick(&s)==-1);assert(sched_tick(&s)==a);
  sched_init(&s);a=sched_spawn(&s,"a",0,1);b=sched_spawn(&s,"b",0,1);c=sched_spawn(&s,"c",0,1);
  for(int i=0;i<301;i++)sched_tick(&s);
  assert(s.tasks[a].ticks_run==100&&s.tasks[b].ticks_run==100&&s.tasks[c].ticks_run==100);
  puts("PASS: lifecycle, capability gate, fairness, accounting, slot reuse, deadline wrap");return 0;
}
