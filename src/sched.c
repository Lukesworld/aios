#include "sched.h"
/* Single-owner scheduling policy only; not an IRQ context switch or SMP. */
static int live(int state){return state==TASK_READY||state==TASK_RUNNING||state==TASK_BLOCKED;}
static void reset_task(struct task*t,int pid){
  t->state=TASK_FREE;t->pid=pid;t->caps=0;t->rsp=0;t->cr3=0;
  t->ticks_run=0;t->wake_tick=0;t->priority=1;
  for(int j=0;j<16;j++)t->name[j]=0;
}
void sched_init(struct sched*s){
  for(int i=0;i<SCHED_MAX_TASKS;i++)reset_task(&s->tasks[i],i);
  s->current=-1;s->last_selected=-1;s->tick=0;s->quantum_left=0;
}
int sched_spawn(struct sched*s,const char*name,u32 caps,int priority){
  if(!name)return -1;
  for(int i=0;i<SCHED_MAX_TASKS;i++){
    if(s->tasks[i].state!=TASK_FREE&&s->tasks[i].state!=TASK_DONE)continue;
    struct task*t=&s->tasks[i];reset_task(t,i);
    t->caps=caps;t->priority=priority<1?1:(priority>8?8:priority);
    int j=0;while(j<15&&name[j]){t->name[j]=name[j];j++;}
    t->state=TASK_READY;return i;
  }
  return -1;
}
static void clear_current(struct sched*s,int pid){
  if(s->current==pid){s->current=-1;s->quantum_left=0;}
}
void sched_exit(struct sched*s,int pid){
  if(pid<0||pid>=SCHED_MAX_TASKS||!live(s->tasks[pid].state))return;
  struct task*t=&s->tasks[pid];t->state=TASK_DONE;t->caps=0;t->rsp=0;t->cr3=0;t->wake_tick=0;
  clear_current(s,pid);
}
void sched_block(struct sched*s,int pid,u64 wake_tick){
  if(pid<0||pid>=SCHED_MAX_TASKS||!live(s->tasks[pid].state))return;
  s->tasks[pid].state=TASK_BLOCKED;s->tasks[pid].wake_tick=wake_tick;
  clear_current(s,pid);
}
/* Modular absolute deadlines; caller must use intervals shorter than 2^63 ticks. */
static int reached(u64 now,u64 deadline){return (now-deadline)<(1UL<<63);}
int sched_tick(struct sched*s){
  s->tick++;
  for(int i=0;i<SCHED_MAX_TASKS;i++){
    struct task*t=&s->tasks[i];
    if(t->state==TASK_BLOCKED&&reached(s->tick,t->wake_tick)){t->state=TASK_READY;t->wake_tick=0;}
  }
  if(s->current>=0&&s->tasks[s->current].state==TASK_RUNNING){
    struct task*t=&s->tasks[s->current];t->ticks_run++;
    if(--s->quantum_left>0)return s->current;
    t->state=TASK_READY;
  }
  int start=(s->last_selected+1)%SCHED_MAX_TASKS;
  for(int k=0;k<SCHED_MAX_TASKS;k++){
    int i=(start+k)%SCHED_MAX_TASKS;
    if(s->tasks[i].state==TASK_READY){
      s->tasks[i].state=TASK_RUNNING;s->current=i;s->last_selected=i;
      s->quantum_left=s->tasks[i].priority*2;return i;
    }
  }
  s->current=-1;s->quantum_left=0;return -1;
}
u32 syscall_required_cap(u64 nr){
  switch(nr){
    case SYS_EXIT: case SYS_YIELD: case SYS_SLEEP: case SYS_GETPID: return 0;
    case SYS_WRITE: case SYS_READ: return CAP_CONSOLE;
    case SYS_OPEN: case SYS_CLOSE: return CAP_FS_READ;
    case SYS_AI_ASK: return CAP_AI;
    case SYS_LEDGER_ADD: return CAP_LEDGER;
    case SYS_NET_HTTP: return CAP_NET;
    default: return ~0u;
  }
}
int syscall_allowed(struct sched*s,int pid,u64 nr){
  if(pid<0||pid>=SCHED_MAX_TASKS)return 0;
  struct task*t=&s->tasks[pid];
  if(t->state!=TASK_READY&&t->state!=TASK_RUNNING)return 0;
  u32 need=syscall_required_cap(nr);
  if(need==~0u)return 0;
  return (t->caps&need)==need;
}
