#include "elf_loader.h"
static u16 rd16(const u8*p){return (u16)(p[0]|(p[1]<<8));}
static u32 rd32(const u8*p){return (u32)p[0]|((u32)p[1]<<8)|((u32)p[2]<<16)|((u32)p[3]<<24);}
static u64 rd64(const u8*p){u64 v=0;for(int i=7;i>=0;i--)v=(v<<8)|p[i];return v;}
int elf_parse(const u8*image,u64 len,struct elf_image*out){
  if(len<64) return ELF_E_TRUNC;
  if(image[0]!=0x7f||image[1]!='E'||image[2]!='L'||image[3]!='F') return ELF_E_MAGIC;
  if(image[4]!=2||image[5]!=1) return ELF_E_CLASS; /* 64-bit LE */
  u16 type=rd16(image+16), machine=rd16(image+18);
  if(machine!=0x3e) return ELF_E_MACHINE; /* x86-64 */
  if(type!=2&&type!=3) return ELF_E_TYPE; /* EXEC or DYN */
  u64 entry=rd64(image+24), phoff=rd64(image+32);
  u16 phentsize=rd16(image+54), phnum=rd16(image+56);
  if(phentsize<56||phnum>64) return ELF_E_SEGMENT;
  if(phoff+((u64)phnum*phentsize)>len) return ELF_E_TRUNC;
  out->entry=entry; out->nsegments=0; out->load_base=~0ULL; out->load_end=0;
  for(int i=0;i<phnum;i++){
    const u8*ph=image+phoff+(u64)i*phentsize;
    if(rd32(ph)!=1) continue; /* PT_LOAD only */
    u32 flags=rd32(ph+4);
    u64 off=rd64(ph+8), vaddr=rd64(ph+16), filesz=rd64(ph+32), memsz=rd64(ph+40);
    if(filesz>memsz) return ELF_E_SEGMENT;
    if(off+filesz>len) return ELF_E_TRUNC;
    if((flags&2)&&(flags&1)) return ELF_E_WX; /* writable+executable rejected */
    if(out->nsegments>=ELF_MAX_SEGMENTS) return ELF_E_SEGMENT;
    struct elf_segment*s=&out->seg[out->nsegments++];
    s->vaddr=vaddr; s->memsz=memsz; s->filesz=filesz; s->flags=flags;
    if(vaddr<out->load_base) out->load_base=vaddr;
    if(vaddr+memsz>out->load_end) out->load_end=vaddr+memsz;
  }
  if(out->nsegments==0) return ELF_E_SEGMENT;
  int entry_ok=0;
  for(int i=0;i<out->nsegments;i++){
    struct elf_segment*s=&out->seg[i];
    if((s->flags&1)&&entry>=s->vaddr&&entry<s->vaddr+s->memsz) entry_ok=1;
  }
  if(!entry_ok) return ELF_E_RANGE;
  return ELF_OK;
}
int elf_load(const u8*image,u64 len,u8*mem,u64 memsz,u64 base_vaddr,struct elf_image*out){
  int rc=elf_parse(image,len,out);
  if(rc!=ELF_OK) return rc;
  u64 phoff=rd64(image+32); u16 phentsize=rd16(image+54), phnum=rd16(image+56);
  for(u64 i=0;i<memsz;i++) mem[i]=0;
  for(int i=0;i<phnum;i++){
    const u8*ph=image+phoff+(u64)i*phentsize;
    if(rd32(ph)!=1) continue;
    u64 off=rd64(ph+8), vaddr=rd64(ph+16), filesz=rd64(ph+32), msz=rd64(ph+40);
    if(vaddr<base_vaddr) return ELF_E_RANGE;
    u64 dst=vaddr-base_vaddr;
    if(dst+msz>memsz) return ELF_E_RANGE;
    for(u64 j=0;j<filesz;j++) mem[dst+j]=image[off+j];
  }
  return ELF_OK;
}
