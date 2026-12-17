# AIOS Linux edition — prototype
Standard Alpine Linux virt kernel (7.3.9-0-virt) + AIOS userland: GUI, own AI
(ai-core v2, 2,176,640 params, int8 weights), ledger, agentd, httpd:8080.
GPU: virtio-gpu DRM (card0+renderD128+fb0) in guest; WebGPU is the browser
client acceleration path. QPU/quantum removed from userland and marketing.
Build: ./build.sh   Boot test: python3 boot-test.py
QEMU: -cdrom aios-linux.iso -device virtio-vga -nic user,model=virtio-net-pci

## Nested virtual computer (17 Dec 2026)
This morning's own x86 virtual computer (native C vcomputer, static) + AIOS v2 guest
are contained in this optimized Linux edition: `/bin/vcomputer`,
`/usr/share/aios/vcomputer/guest-v2.img` + `state.img`. Run `vcomputer-nested`
inside the guest, or boot with `aios.nested=1`. Nested proof: outer Linux READY,
inner AIOS v2 READY/DHCP/GUI fb 476566/480000 nonblank (QEMU TCG 110s, 1.5 MIPS
double-emulation; native host ~15-22 MIPS). Log: nested-boot-log.txt
