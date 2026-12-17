# AIOS v1 — Muse<->Gemini virtual computer (from-scratch OS)
## Boot
qemu-system-x86_64 -m 256 -cdrom build/aios-v1.iso \
  -drive file=build/state.img,format=raw,if=ide \
  -netdev user,id=n0 -device e1000,netdev=n0,romfile= -serial stdio
GUI 1280x1024 glass desktop for Ben; COM1 serial shell for AI (OK/ERR).
## Shell
help echo mem progs run <name> ledger [export|add <t>] ai <msg>
train [steps] aigen [seed] asm asmfull mkprog save disk mouse
ls cat <f> write <f> <text> rm <f> mkdir <d>
net [status|dhcp|on|off] ping <host> dns <name>
http <host[:port]> [path] proxy <ip:port>|off
theme <0-3> accent <0-3> version ticks clear halt reboot
## Programs
terminal browser editor files qpu12 ledger ai settings about vm user.
Editor save/load via filesystem (editor.txt); Assemble creates bytecode
program; asmfull creates sum100 (assembler, not AI).
## AI
ai <msg>: own transformer (ai-core int8 weights embedded).
train: self-training MLP inside OS, loss printed, weights persisted.
Tiny models, honest limits. AI generates/answers only.
## Network
e1000 + DHCP/DNS/TCP/HTTP. Browser window renders page text.
Proxy use is labelled in UI. Direct DNS may fail behind proxy-only egress.
## Handoff
Send source + build/aios-v1.iso + build/state.img + HANDOFF.json.
Receiver: ./build.sh, python3 tools/verify_v1.py, check receipts,
extend, seal ledger, return next version.
