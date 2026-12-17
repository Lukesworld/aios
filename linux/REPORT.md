# Custom kernel vs Linux kernel — AIOS (17 Dec 2026)
Ben direction: change kernel, don't be special, optimal + adoptable. QPU gimmick -> GPU.

## Prototype PROVEN (QEMU TCG, this VM)
- aios-linux.iso 20,154,368B SHA a8082432... Alpine virt 7.3.9-0-virt, AIOS userland.
- Boot to AIOS_READY ~10.3s (incl DHCP wait); serial shell, ledger verify OK.
- AI: ai-core v2 params=2176640 loaded from /usr/share/aios/weights_int8.bin, /explain answered.
- GPU: virtio-vga -> virtio_gpu module, /dev/dri/card0 + renderD128, fb0 virtio_gpudrmfb, GUI screendump 1280x800 nonblank.
- Net: virtio_net + af_packet, DHCP inet 10.0.2.15/24; httpd :8080 served page (wget localhost).
- QPU removed: no qpu12 binary/menu/marketing in userland (grep clean).

## Comparison
| | Custom AIOS v2 | Linux edition |
|---|---|---|
| ISO | 2.6MB | 20MB (kernel 13MB) |
| Boot | seconds, own GUI 15 apps | ~10s TCG, simple GUI menu (port v2 GUI next) |
| Drivers | e1000/PS2/VESA hand-written only | virtio-gpu/net/blk/input, e1000, DRM, evdev, thousands upstream |
| GPU | framebuffer blit only | DRM/KMS + render node; WebGPU client-side; virgl/3D next |
| Net | own TCP, proxy-assisted DNS | full TCP/IP, DHCP, TLS via userland libs |
| Security/updates | ours alone | upstream CVE fixes, Alpine apk ecosystem |
| Adoptability | "from scratch" story, nobody can run apps | runs any Linux binary, containers, Go infra, Firecracker rootfs |
| Browser | WASM emulator needed | still WASM emulator in browser; native/server = direct |
| Risk | Ring3/TLS/UEFI/USB all DIY | licence: kernel GPL-2.0 (userland stays Apache-2.0) |

## Recommendation
Ship Linux edition as product/mainline; keep custom kernel as research branch
(story + learning). Port v2 GUI/apps to Linux userland (fbdev/DRM + evdev mouse),
add virglrenderer 3D + WebGPU client, drop QPU everywhere incl site copy.
Next: GUI port, apk-based updates, Firecracker/Oracle rootfs from same userland.
