# AIOS v2 — refined edition

For Ben. Built by Muse + Gemini. A new OS from scratch: no Linux underneath.

## Design
One stage, one focal point. Opening an app gives it the whole stage;
nothing overlaps. Green maximises, drag to an edge to snap, double-click
the title to maximise. Press backtick to search apps and actions.
Tab cycles apps, Esc closes. Perth time (AWST) everywhere.
No placeholder text, no clipped text: everything wraps or ellipsises.

## Boot
ISO (El Torito, BIOS) + 1MiB ATA state disk for persistence.
Serial shell on COM1: help lists every command.
Key commands: open <app>, palette [query], welcome, notify <text>,
desktop, maximise, snap left|right, http <host> [path], ai <question>,
train [steps], ls/cat/write/rm/mkdir, ledger export, halt, reboot.

## Inside
Own kernel (x86-64 long mode), glass GUI compositor, e1000 network
(DHCP/ping/DNS/TCP/HTTP), filesystem on state disk, hash-chained ledger,
own AI (embedded transformer + in-OS self-training), QPU-12 Grover demo
(simulated). First boot shows the welcome moment; state persists.
