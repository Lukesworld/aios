#include "sched.h"
void sched_init(struct sched*s){
  for(int i=0;i<SCHED_MAX_TASKS;i++){s->tasks[i].state=TASK_FREE;s->tasks[i].pid=i;}
  s->current=-1; s->tick=0; s->quantum_left=0;
}
int sched_spawn(struct sched*s,const char*name,u32 caps,int priority){
  for(int i=0;i<SCHED_MAX_TASKS;i++){
    if(s->tasks[i].state!=TASK_FREE&&s->tasks[i].state!=TASK_DONE) continue;
    struct task*t=&s->tasks[i];
    t->state=TASK_READY; t->caps=caps; t->ticks_run=0; t->wake_tick=0;
    t->priority=priority<1?1:(priority>8?8:priority);
    int j=0; while(name[j]&&j<15){t->name[j]=name[j];j++;} t->name[j]=0;
    return i;
  }
  return -1;
}
void sched_exit(struct sched*s,int pid){
  if(pid<0||pid>=SCHED_MAX_TASKS) return;
  s->tasks[pid].state=TASK_DONE;
  if(s->current==pid){s->current=-1;s->quantum_left=0;}
}
void sched_block(struct sched*s,int pid,u64 wake_tick){
  if(pid<0||pid>=SCHED_MAX_TASKS) return;
  s->tasks[pid].state=TASK_BLOCKED; s->tasks[pid].wake_tick=wake_tick;
  if(s->current==pid){s->current=-1;s->quantum_left=0;}
}
int sched_tick(struct sched*s){
  s->tick++;
  for(int i=0;i<SCHED_MAX_TASKS;i++)
    if(s->tasks[i].state==TASK_BLOCKED&&s->tick>=s->tasks[i].wake_tick)
      s->tasks[i].state=TASK_READY;
  if(s->current>=0&&s->tasks[s->current].state==TASK_RUNNING){
    s->tasks[s->current].ticks_run++;
    if(--s->quantum_left>0) return s->current;
    s->tasks[s->current].state=TASK_READY;
  }
  int start=s->current<0?0:s->current+1;
  for(int k=0;k<SCHED_MAX_TASKS;k++){
    int i=(start+k)%SCHED_MAX_TASKS;
    if(s->tasks[i].state==TASK_READY){
      s->tasks[i].state=TASK_RUNNING; s->current=i;
      s->quantum_left=s->tasks[i].priority*2; /* quantum scales with priority */
      return i;
    }
  }
  s->current=-1; return -1; /* idle */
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
  if(pid<0||pid>=SCHED_MAX_TASKS) return 0;
  u32 need=syscall_required_cap(nr);
  if(need==~0u) return 0;
  return (s->tasks[pid].caps&need)==need;
}
