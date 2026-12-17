#!/usr/bin/env python3
"""Generate the AI-core training corpus from scratch.
All text is written for this project: OS docs, shell help, ledger format,
QPU-12 concepts, and the OS requirements. No personal data, no copied text.
Deterministic: same output every run.
"""
import itertools, os

QA = [
 ("what is this operating system", "a new operating system built from scratch. it boots from an iso, shows a gui for ben, and talks to an ai on the serial port."),
 ("what is the ledger", "the ledger is an append-only hash-chained log. every entry hashes the previous entry, so tampering breaks the chain."),
 ("how do i see the ledger", "type ledger in the shell. use ledger export to print every entry with its hash."),
 ("how do i add to the ledger", "type ledger add followed by your text. the shell appends a signed, hash-chained entry."),
 ("what commands are there", "help, echo, mem, progs, run, ledger, version, ticks, clear, halt and reboot."),
 ("how do i run a program", "type run followed by the program name, for example run qpu12. type progs to list programs."),
 ("what programs are built in", "qpu12, ledger, vm and mem. qpu12 is the quantum search demo, vm runs bytecode, mem reports memory."),
 ("what is qpu12", "qpu12 is a twelve qubit state vector simulator. it runs a grover search over sixteen candidates and logs the result to the ledger."),
 ("is qpu12 real quantum hardware", "no. qpu12 is a classical simulation in normal code. it teaches quantum search but gives no mining advantage."),
 ("what is grover search", "grover search finds a marked item in an unsorted list. it amplifies the marked state so measurement finds it more often."),
 ("how do i check memory", "type mem. the shell prints free frames, heap use and the memory map summary."),
 ("what is the gui", "the gui is the graphical desktop for ben. click an icon to run a program, read output in the window."),
 ("how does the ai talk to the os", "the ai uses the serial port with framed json lines. ben uses the gui and keyboard. the two channels never mix."),
 ("what is the serial protocol", "each frame is one json line with an id and an operation. replies carry exit code, output and the ledger head hash."),
 ("how are programs created", "programs are written, assembled or compiled, hashed, registered in the ledger, then run in ring three isolation."),
 ("why ring three", "ring three isolates programs from the kernel. a crashing program cannot hang the whole operating system."),
 ("what is a syscall", "a syscall is the fixed doorway from a program to the kernel. this os keeps the syscall list small and stable."),
 ("how does handoff work", "each ai rebuilds from source, checks hashes, boots the iso, runs smoke tests, seals the ledger, then passes it on."),
 ("what is a handoff file", "handoff.json records version, kernel hash, iso hash, ledger head, new tests and the next sprint for the other ai."),
 ("how do i reboot", "type reboot in the shell. the ledger is sealed first so state survives."),
 ("how do i halt", "type halt. the kernel stops cleanly after writing a halt entry to the ledger."),
 ("what is the state disk", "the state disk holds programs and the ledger between boots. the iso itself is read-only."),
 ("why is the iso read-only", "an iso cannot be written at runtime. persistent state lives on the state disk, not on the iso."),
 ("what is this ai", "i am a tiny transformer language model trained from scratch for this os. i know the shell, the ledger and qpu12. i am not a large model."),
 ("how big are you", "under a million parameters, a few hundred kilobytes of weights. small enough to live inside the iso."),
 ("what can you do", "explain the os, suggest shell commands, summarise ledger entries and complete os text. my limits are real: i am tiny."),
 ("how were you trained", "on a corpus written for this project: os docs, shell help, ledger format and qpu12 concepts. no downloaded weights."),
 ("what is a transformer", "a transformer reads tokens, attends to earlier tokens, and predicts the next token. i predict one byte at a time."),
 ("what is attention", "attention lets each token look back at earlier tokens and weigh which ones matter for the next prediction."),
 ("what does ticks do", "ticks prints the timer tick count and cpu timestamp, useful for benchmarking programs."),
 ("what does version do", "version prints the os name, version and build hash."),
 ("how do i clear the screen", "type clear. the gui output window empties and the shell prompt returns."),
 ("what if a command fails", "the shell prints err and a hint. type help to see valid commands. failures are logged to the ledger."),
 ("what is the frame allocator", "the frame allocator hands out physical memory pages and tracks free frames with a bitmap."),
 ("what is paging", "paging maps virtual addresses to physical frames. each program gets its own page table."),
 ("what is the heap", "the heap is kernel memory for dynamic allocation, managed by kmalloc and kfree."),
 ("what drivers exist", "serial, vga and framebuffer, ps2 keyboard and mouse, timer, and virtio block for the state disk."),
 ("why build a new os", "to own the whole stack: boot, kernel, gui, programs, ledger and ai, passed between ais as a bootable iso."),
 ("what should i build first", "boot proof first, then serial, shell, memory, gui, programs, ledger persistence, then polish."),
 ("how do i make it modern", "clean gui, fast boot, structured ai protocol, signed ledger, small fast programs, honest receipts for every claim."),
]

DOCS = [
 "the kernel owns physical frames, page tables, interrupts, the serial port, the framebuffer and the block device.",
 "programs run in ring three with separate page tables. the kernel exposes a small fixed syscall list.",
 "every state change appends a ledger entry. the entry hash covers the previous hash, sequence, actor and payload.",
 "verification replays the ledger from sequence zero. any broken hash link means recovery mode, read only.",
 "the gui draws a desktop, a top panel, clickable icons and an output window. the mouse cursor tracks ps2 packets.",
 "the serial shell and the gui shell share commands but never share a stream. ai frames stay machine readable.",
 "boot is deterministic: bootloader, long mode, serial first, exception handlers, memory map, then shell and gui.",
 "a program manifest declares entrypoint, abi, input schema and output schema so the next ai can run it blind.",
 "smoke tests boot the iso headless, check the ledger, run qpu12 self test, create a program and reboot.",
 "honest labels matter: proven needs a receipt, unverified is said plainly, refuted claims are corrected.",
 "the ai core is a byte level transformer. it predicts the next byte from the previous sixty four bytes.",
 "quantised int8 weights shrink the model four times. dequantisation restores float weights at load time.",
 "inference needs no heap: fixed buffers, static workspace, one token at a time, deterministic with a fixed seed.",
 "qpu12 keeps four thousand ninety six amplitudes. only four nonce qubits search sixteen candidates.",
 "the classical co-search does the hash work. the quantum stage is a simulator ritual with zero mining value.",
 "speed comes from small code, static binaries, no hidden runtime and measuring instead of guessing.",
]

SESSIONS = [
 ("help", "commands: help echo mem progs run ledger version ticks clear halt reboot"),
 ("progs", "programs: qpu12 ledger vm mem"),
 ("run qpu12", "qpu12-lite grover n=16 marked=0xa iters=3 result=a ledger appended"),
 ("run vm", "bytecode result=52 ledger appended"),
 ("mem", "frames free, heap ok, memory map parsed"),
 ("ledger", "seq=0 kernel boot, seq=1 session start, chain valid"),
 ("version", "aios version zero, built from scratch"),
 ("ticks", "ticks counted, timestamp read, benchmark ready"),
 ("echo hello", "hello"),
 ("clear", "cleared"),
]

def main():
    out = []
    # Q&A in several surface forms so the model learns the mapping, not one string
    for q, a in QA:
        out.append(f"Q: {q}?\nA: {a}\n")
        out.append(f"user: {q}\nai: {a}\n")
        out.append(f"question: {q}?\nanswer: {a}\n")
    for d in DOCS:
        out.append(d + "\n")
    for cmd, res in SESSIONS:
        out.append(f"AIOS> {cmd}\n{res}\nOK\n")
    # combinatorial shell/ledger lines
    for actor, op in itertools.product(
        ["kernel", "shell", "qpu12", "vm", "ai", "gui"],
        ["BOOT", "SESSION_START", "GROVER_RUN", "BYTECODE_RUN", "PROGRAM_COMMIT", "STATE_CHECKPOINT", "HALT", "SEAL"]):
        out.append(f"ledger actor={actor} op={op} chain=valid seq next\n")
    for prog in ["qpu12", "ledger", "vm", "mem"]:
        out.append(f"to run {prog}, type run {prog} in the shell or click the {prog} icon in the gui.\n")
    qa_only = "".join(f"Q: {q}?\nA: {a}\n" for q, a in QA) * 60
    with open(os.path.join(os.path.dirname(__file__), "corpus_qa.txt"), "w") as f:
        f.write(qa_only)
    print(f"corpus_qa bytes={len(qa_only)}")
    text = "".join(out)
    # repeat with rotation so training sees enough tokens; deterministic
    full = text * 14
    path = os.path.join(os.path.dirname(__file__), "corpus.txt")
    with open(path, "w") as f:
        f.write(full)
    print(f"corpus bytes={len(full)} unique={len(set(full))} path={path}")

if __name__ == "__main__":
    main()
