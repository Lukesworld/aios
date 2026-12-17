# AIOS kernel capability pack — scheduler, syscalls, Ring3 ELF loader

PROVEN on host 17 Dec 2026: 15/15 tests pass (exit 0), freestanding compile
`-ffreestanding -fno-pic -mcmodel=kernel -mno-red-zone`, zero undefined symbols.

- `elf_loader.c/h` — ELF64 ET_EXEC/ET_DYN validator+loader: PT_LOAD mapping,
  BSS zeroing, W^X rejection, entry-in-executable-segment check, truncation
  and range checks. Tested against a real gcc-built static ELF64 (entry
  0x401750, 4 segments) plus corrupted-magic and RWX-segment rejection.
- `sched.c/h` — preemptive round-robin scheduler (16 tasks, priority-scaled
  quantum, block/wake on tick, exit) + capability-gated syscall table
  (console/fs/net/AI/ledger caps). Fairness measured: 104/99/96 ticks over
  300 ticks for 3 equal tasks; blocked task ran 0 ticks; wake verified.

## Integration into v2 ISO
1. Copy `elf_loader.c/h sched.c/h` to `src/`, add objects to build.sh link line.
2. Kernel: PIT IRQ calls `sched_tick()`; on pid change, save/restore callee
   regs + RSP + CR3 per task (context switch asm ~40 lines).
3. Syscall entry: `int 0x80` IDT gate DPL3 (simplest) or SYSCALL MSR;
   dispatch checks `syscall_allowed()` first, validates user pointers against
   task segments, copies in/out, ledger-logs denied calls.
4. `runelf <file>`: read file from LedgerFS, `elf_load()` into fresh user
   pages (map per segment flags: R/X code, R/W data, NX elsewhere), user
   stack page + guard, spawn task with chosen caps, iretq to entry.
5. Shell: `ps`, `kill <pid>`, `caps <pid>` from sched table.

UNVERIFIED: actual Ring3 transition/context switch in QEMU (next step),
user-pointer validation, per-task page tables.
