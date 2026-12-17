/* AIOS Ring3 ELF64 loader prototype — freestanding, no libc.
   Parses/validates ELF64 ET_EXEC/ET_DYN, maps PT_LOAD segments into a
   caller-provided user address-space buffer with W^X checks, returns entry.
   Kernel integration: map pages user+NX/X per segment flags, set up user
   stack, iretq to entry with RSP=user stack. See README.md. */
#ifndef AIOS_ELF_LOADER_H
#define AIOS_ELF_LOADER_H
typedef unsigned char u8; typedef unsigned short u16;
typedef unsigned int u32; typedef unsigned long u64;
#define ELF_OK 0
#define ELF_E_MAGIC -1
#define ELF_E_CLASS -2
#define ELF_E_MACHINE -3
#define ELF_E_TYPE -4
#define ELF_E_TRUNC -5
#define ELF_E_SEGMENT -6
#define ELF_E_WX -7
#define ELF_E_RANGE -8
#define ELF_MAX_SEGMENTS 8
struct elf_segment { u64 vaddr; u64 memsz; u64 filesz; u32 flags; };
struct elf_image {
  u64 entry; int nsegments;
  struct elf_segment seg[ELF_MAX_SEGMENTS];
  u64 load_base; u64 load_end;
};
/* Validate + describe. image = file bytes, len = file size. */
int elf_parse(const u8 *image, u64 len, struct elf_image *out);
/* Copy PT_LOAD contents into mem[0..memsz) representing user space based at
   base_vaddr; zero BSS. Returns ELF_OK or error. Caller enforces page perms. */
int elf_load(const u8 *image, u64 len, u8 *mem, u64 memsz, u64 base_vaddr,
             struct elf_image *out);
#endif
