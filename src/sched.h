/* AIOS scheduler + syscall prototype — freestanding.
   Round-robin policy over fixed task table, capability-gated syscalls.
   Kernel integration: PIT tick calls sched_tick(), context switch saves
   callee regs + RSP per task, syscall via int 0x80 or SYSCALL MSR, user
   pointers validated against task address space before copy. README.md. */
#ifndef AIOS_SCHED_H
#define AIOS_SCHED_H
typedef unsigned char u8; typedef unsigned int u32; typedef unsigned long u64;
#define SCHED_MAX_TASKS 16
#define TASK_FREE 0
#define TASK_READY 1
#define TASK_RUNNING 2
#define TASK_BLOCKED 3
#define TASK_DONE 4
/* capability bits */
#define CAP_CONSOLE 1u
#define CAP_FS_READ 2u
#define CAP_FS_WRITE 4u
#define CAP_NET 8u
#define CAP_AI 16u
#define CAP_LEDGER 32u
struct task {
  int state; int pid; u32 caps; u64 rsp; u64 cr3;
  u64 ticks_run; u64 wake_tick; int priority; /* 1..8, higher = longer quantum */
  char name[16];
};
struct sched { struct task tasks[SCHED_MAX_TASKS]; int current; u64 tick; int quantum_left; int last_selected; };
void sched_init(struct sched*s);
int sched_spawn(struct sched*s,const char*name,u32 caps,int priority); /* pid or -1 */
void sched_exit(struct sched*s,int pid);
/* Absolute deadline; intervals must be shorter than 2^63 ticks. */
void sched_block(struct sched*s,int pid,u64 wake_tick);
/* Advance one tick; returns pid that should run now (may equal current). */
int sched_tick(struct sched*s);
/* Syscalls */
#define SYS_EXIT 0
#define SYS_WRITE 1
#define SYS_READ 2
#define SYS_OPEN 3
#define SYS_CLOSE 4
#define SYS_YIELD 5
#define SYS_SLEEP 6
#define SYS_AI_ASK 7
#define SYS_LEDGER_ADD 8
#define SYS_NET_HTTP 9
#define SYS_GETPID 10
#define SYS_MAX 11
/* Returns required capability for syscall number, 0 = none, ~0u = invalid. */
u32 syscall_required_cap(u64 nr);
/* Gate check: 1 allowed, 0 denied (capability or invalid). */
int syscall_allowed(struct sched*s,int pid,u64 nr);
#endif
