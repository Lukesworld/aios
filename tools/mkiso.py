#!/usr/bin/env python3
"""Minimal ISO9660 + El Torito writer (own code, no xorriso needed).
Boot image loaded no-emulation at 0x7c00, sector count covers whole image."""
import struct, sys, os
SECT=2048
def both16(v): return struct.pack('<H',v)+struct.pack('>H',v)
def both32(v): return struct.pack('<I',v)+struct.pack('>I',v)
def dir_record(extent,size,flags,name):
    if isinstance(name,str): name=name.encode()
    ln=33+len(name)
    if ln%2: ln+=1
    r=bytearray(ln)
    r[0]=ln; r[2:10]=both32(extent); r[10:18]=both32(size)
    r[18:25]=bytes([126,12,17,4,17,0,40])  # 2026-12-17
    r[25]=flags; r[28:32]=both16(1); r[32]=len(name); r[33:33+len(name)]=name
    return bytes(r)
def main():
    boot=open(sys.argv[1],'rb').read()
    out=sys.argv[2]
    files=[("BOOT.IMG;1",boot)]
    for extra in sys.argv[3:]:
        name=os.path.basename(extra).upper().replace('-','_')[:8]+";1"
        files.append((name,open(extra,'rb').read()))
    # layout
    L_PVD,L_BOOT,L_TERM,L_PTL,L_PTM,L_ROOT,L_CAT=16,17,18,19,20,21,22
    lba=23; extents={}
    for name,data in files:
        extents[name]=lba; lba+=(len(data)+SECT-1)//SECT
    total=lba
    img=bytearray(total*SECT)
    def put(lba,data): img[lba*SECT:lba*SECT+len(data)]=data
    # root dir
    root=dir_record(L_ROOT,SECT,2,b'\x00')+dir_record(L_ROOT,SECT,2,b'\x01')
    for name,data in files: root+=dir_record(extents[name],len(data),0,name)
    put(L_ROOT,root)
    # path tables
    pt=bytes([1,0])+struct.pack('<I',L_ROOT)+struct.pack('<H',1)+b'\x00\x00'
    put(L_PTL,pt)
    ptm=bytes([1,0])+struct.pack('>I',L_ROOT)+struct.pack('>H',1)+b'\x00\x00'
    put(L_PTM,ptm)
    # PVD
    pvd=bytearray(SECT); pvd[0]=1; pvd[1:6]=b'CD001'; pvd[6]=1
    pvd[40:72]=b'AIOS_V1'.ljust(32,b' ')
    pvd[80:88]=both32(total); pvd[120:124]=both16(1); pvd[124:128]=both16(1)
    pvd[128:132]=both16(SECT); pvd[132:140]=both32(len(pt))
    pvd[140:144]=struct.pack('<I',L_PTL); pvd[148:152]=struct.pack('>I',L_PTM)
    pvd[156:156+34]=dir_record(L_ROOT,SECT,2,b'\x00')
    pvd[813]=1
    put(L_PVD,bytes(pvd))
    # boot record volume descriptor
    br=bytearray(SECT); br[0]=0; br[1:6]=b'CD001'; br[6]=1
    br[7:39]=b'EL TORITO SPECIFICATION'.ljust(32,b'\x00')
    br[71:75]=struct.pack('<I',L_CAT)
    put(L_BOOT,bytes(br))
    term=bytearray(SECT); term[0]=255; term[1:6]=b'CD001'; term[6]=1
    put(L_TERM,bytes(term))
    # boot catalog
    cat=bytearray(SECT)
    val=bytearray(32); val[0]=1; val[1]=0
    val[4:28]=b'AIOS'.ljust(24,b'\x00'); val[30]=0x55; val[31]=0xaa
    csum=(-sum(struct.unpack('<16H',bytes(val))))&0xffff
    val[28:30]=struct.pack('<H',csum)
    cat[0:32]=val
    sectors=(len(boot)+511)//512
    init=bytearray(32); init[0]=0x88; init[1]=0  # bootable, no emulation
    init[6:8]=struct.pack('<H',sectors)
    init[8:12]=struct.pack('<I',extents["BOOT.IMG;1"])
    cat[32:64]=init
    put(L_CAT,bytes(cat))
    for name,data in files: put(extents[name],data)
    open(out,'wb').write(img)
    print(f"iso {out} bytes={len(img)} sectors={total} boot_sectors512={sectors} boot_lba={extents['BOOT.IMG;1']}")
if __name__=='__main__': main()
