#!/usr/bin/env python3
"""Generate ai-core v2 corpus from scratch. All text authored here or
generated from templates/tables in this file. No downloaded text, no
pretrained data, no personal data beyond the first name Ben (the OS user,
already in v1). Deterministic."""
import random, os, hashlib

rng = random.Random(20261217)
HERE = os.path.dirname(os.path.abspath(__file__))

# ---------- core OS Q&A (authored) ----------
QA = [
("what is this operating system","aios is a new operating system built from scratch. it boots from an iso, shows a modern gui desktop, and has a built in ai assistant, a signed ledger, programs, files, settings and a network stack."),
("what is aios","aios is our own operating system. it is not linux and not windows. it has its own kernel, gui, shell, filesystem, ledger, browser and ai."),
("who made aios","aios was built by ben with Muse and gemini. ben directs it, the ai models write and test the code, and every build is checked in a virtual machine before it is trusted."),
("what is the ledger","the ledger is an append-only hash-chained log. every entry hashes the previous entry, so tampering breaks the chain and the change can be detected."),
("how do i see the ledger","open the ledger window, or type ledger export in the terminal to print every entry with its hash."),
("why does the ledger use hashes","hashes link each entry to the one before it. if someone edits an old entry, its hash changes and every later link fails, so the edit is exposed."),
("what is a hash","a hash is a short fingerprint computed from data. the same data always gives the same hash, and changing one byte changes the fingerprint completely."),
("what is qpu12","qpu12 is a twelve qubit state vector simulator. it runs a grover search over sixteen candidates and logs the result to the ledger."),
("is qpu12 a real quantum computer","no. qpu12 is a classical simulation running in normal code. it teaches quantum search but it is not quantum hardware and it gives no mining advantage."),
("what does qpu mean","qpu means quantum processing unit. in aios the name is used for the simulated twelve qubit processor, not for physical quantum hardware."),
("what is grover search","grover search finds a marked item in an unsorted list. it amplifies the marked state so that measurement finds it more often than guessing."),
("what is a qubit","a qubit is the quantum version of a bit. a bit is zero or one. a qubit can be in a mixture of zero and one until it is measured."),
("how many qubits does qpu12 simulate","qpu12 simulates twelve qubits, which is a state vector of four thousand and ninety six amplitudes."),
("can qpu12 mine crypto","no. qpu12 searches sixteen candidates in a toy problem. real mining needs an enormous search and real hardware, so qpu12 earns nothing."),
("what programs are built in","terminal, browser, editor, files, qpu12, ledger, ai assistant, settings, about and a bytecode vm."),
("how do i run a program","click its icon in the dock, or type run followed by the program name in the terminal, for example run qpu12."),
("how do i list programs","type progs in the terminal, or look at the dock at the bottom of the desktop."),
("what is the terminal","the terminal is a text window where you type commands. it talks to the shell, which runs programs and prints their output."),
("what commands are there","help, echo, mem, progs, run, ls, cat, write, ledger, net, ping, dns, http, train, theme, save, disk, version, clear, halt and reboot."),
("how do i get help","type help in the terminal. it lists every shell command with a short description."),
("how do i check memory","type mem in the terminal. it prints free memory, heap use and the memory map summary."),
("what is the gui","the gui is the graphical desktop. it has windows, a dock, widgets and themes. you click icons to run programs and drag windows to move them."),
("how do i change the theme","open settings and pick a theme and accent colour, or type theme followed by a number in the terminal. the choice is saved on the state disk."),
("what is settings","settings is where you change the theme, accent, network switch and ai training options. changes persist across reboot."),
("how do i turn the network off","open settings and switch the network off, or type net off in the terminal. type net on to turn it back on."),
("does aios have internet","yes. aios has its own network driver and tcp stack. it gets an address by dhcp and the browser fetches web pages over http."),
("what is dhcp","dhcp is how a computer asks the network for an address. the router or host replies with an ip address, gateway and dns server."),
("what is an ip address","an ip address is the number that identifies a computer on a network, like 10.0.2.15. packets are sent to that number."),
("what is dns","dns turns names like example.com into ip addresses. without dns you would have to remember numbers for every site."),
("what is http","http is the protocol browsers use to fetch web pages. the browser sends a request and the server replies with the page."),
("how do i open a web page","open the browser, type the address, and press fetch page. the page text is shown in the browser window."),
("what is the browser","the browser is a small web program. it fetches pages over the aios tcp stack and shows their text. it does not run javascript yet."),
("what is tcp","tcp is a reliable connection protocol. it numbers packets, waits for acknowledgements and resends anything that is lost."),
("what is ethernet","ethernet is the wired network standard. aios drives an emulated e1000 ethernet card in the virtual machine."),
("how do i ping","type ping followed by an address, for example ping 10.0.2.2. replies show the round trip time in milliseconds."),
("what is the filesystem","the filesystem stores files and folders on the state disk. it survives reboot, so your notes, settings, ledger and ai weights are kept."),
("how do i list files","open the files window, or type ls in the terminal."),
("how do i read a file","type cat followed by the file name, for example cat note.txt."),
("how do i write a file","use the editor and save, or type write followed by the name and text in the terminal."),
("how do i delete a file","type rm followed by the file name. deleted files are recorded in the ledger."),
("what is the editor","the editor is a small text program. you type notes or code and save them to the filesystem."),
("what is the state disk","the state disk is the writable disk that holds the ledger, files, settings, programs and ai weights between boots."),
("what is an iso","an iso is a disk image file. aios ships as a bootable iso that a real computer or a virtual machine can start from."),
("how do i boot aios","write the iso to a usb stick and boot a pc from it, or open the iso in qemu or another virtual machine."),
("what is qemu","qemu is a pretend computer in software. it emulates a cpu, disk, network card and screen so an operating system can run inside it safely."),
("what is a virtual machine","a virtual machine is a computer simulated by software. the operating system inside thinks it has real hardware."),
("what is a kernel","the kernel is the core of the operating system. it manages memory, devices, programs and the screen, and everything else runs on top of it."),
("what is a driver","a driver is code that talks to one piece of hardware, like the network card, disk or keyboard."),
("what is the shell","the shell reads commands, runs programs and prints output. the terminal window is where you talk to the shell."),
("who are you","i am the built in ai assistant for aios. i was trained from scratch on aios documentation, shell help and simple questions. i am small, so my limits are real."),
("are you an llm","i am a small language model, a transformer with a few million parameters. i am not a large model like Muse or gemini."),
("how were you trained","i was trained from scratch on text written for this project: operating system docs, questions and answers, and simple english. no downloaded weights were used."),
("do you train yourself","yes. aios can train a small network inside the operating system and save the weights to the state disk, so training continues after reboot."),
("what is a transformer","a transformer is a neural network that reads text and predicts the next character or word. attention lets it look back at earlier text to decide what comes next."),
("what is a parameter","a parameter is one learned number in a neural network. more parameters can learn more patterns, but they need more memory and more training."),
("what is loss","loss measures how wrong the model predictions are. training adjusts the parameters to make the loss go down."),
("why do you garble text","i am small and my training text is limited. outside the topics i learned, my predictions drift and the text stops making sense."),
("how can you get better","more parameters, more and better training text, longer training, and a longer context window all help. that is why this version is bigger than the last one."),
("what is context","context is the text the model can look back at when predicting. a longer context means it can follow longer questions and answers."),
("what is attention","attention is how a transformer weighs earlier words. each position looks at previous positions and mixes in the ones that matter most."),
("what is a token","a token is one unit of text the model reads. this model reads bytes, so each character is roughly one token."),
("can you write code","i can suggest simple commands and explain programs, but i am too small to write large programs reliably. check anything i suggest with help."),
("can you control the computer","no. i answer questions and suggest commands. the kernel and ben stay in control, and important actions are recorded in the ledger."),
("is aios secure","aios keeps a signed ledger, uses fresh session keys, and the network can be switched off. it is young software, so it should not hold secrets yet."),
("what is a session key","a session key is a fresh secret made at boot and thrown away at shutdown. it signs the ledger for that session only."),
("how do i reboot","type reboot in the terminal. the ledger is sealed and saved before the machine restarts."),
("how do i shut down","type halt in the terminal. state is saved to the disk first."),
("what happens when i reboot","the ledger, files, settings, programs and ai weights are restored from the state disk, and the boot count goes up by one."),
("what is the about window","about shows the aios version, build information and what the system contains."),
("what is the vm","the vm runs small bytecode programs in isolation. programs created inside aios run there so a bug cannot crash the kernel."),
("how are programs created","a program is written or assembled inside aios, hashed, registered in the ledger, saved to the state disk, then run in the vm."),
("what is bytecode","bytecode is a simple instruction format for a virtual machine. it is easier to run safely than raw machine code."),
("what is an assembler","an assembler turns human readable instructions into machine code bytes that a cpu or vm can execute."),
("what is a compiler","a compiler translates source code into machine code. aios is built with a c compiler on the host and aims to compile programs itself later."),
("what is ring three","ring three is the least privileged cpu mode. user programs run there so they cannot touch kernel memory directly."),
("what is paging","paging is how the cpu maps virtual addresses to physical memory in blocks called pages. it protects programs from each other."),
("what is a framebuffer","a framebuffer is the memory that holds the screen image. the gui draws windows into it and the display shows the result."),
("how does the mouse work","the ps2 mouse reports movement and clicks. the gui moves the cursor, focuses windows and presses buttons."),
("how does the keyboard work","key presses arrive as scan codes. the kernel turns them into characters for the terminal and editor."),
("what time is it","the clock widget shows the time from the real time clock. check the top bar of the desktop."),
("hello","hello. i am the aios assistant. ask me about the ledger, qpu12, programs, files, settings or the network."),
("hi","hi. ask me how to run a program, change the theme, use the browser or read the ledger."),
("how are you","i am running well. my weights are loaded, the ledger chain is intact and the network is up."),
("thank you","you are welcome. type help in the terminal if you want the full command list."),
("goodbye","goodbye. your files, settings and ledger are saved on the state disk."),
("what can you do","i can explain aios, suggest shell commands, summarise the ledger and answer simple questions. i cannot browse the web or control the machine myself."),
("tell me a joke","why did the kernel go to the doctor? it had a bad page fault. i am a small model, so that is about my level."),
("what is your name","i am the ai core assistant built into aios. ben has not given me a personal name yet."),
]

# ---------- general simple English Q&A (authored) ----------
GENERAL = [
("what colour is the sky","the sky looks blue in the daytime because air scatters blue sunlight more than other colours."),
("why is the sky blue","sunlight is scattered by air molecules, and blue light scatters the most, so the sky looks blue."),
("what is the sun","the sun is the star at the centre of our solar system. earth orbits it once every year."),
("how many days are in a week","there are seven days in a week: monday, tuesday, wednesday, thursday, friday, saturday and sunday."),
("how many months are in a year","there are twelve months in a year, from january to december."),
("how many hours are in a day","there are twenty four hours in a day."),
("how many minutes are in an hour","there are sixty minutes in an hour, and sixty seconds in a minute."),
("what is water made of","water is made of hydrogen and oxygen: two hydrogen atoms and one oxygen atom in each molecule."),
("what do plants need to grow","plants need sunlight, water, air and nutrients from the soil to grow."),
("what is gravity","gravity is the force that pulls objects toward each other. it keeps your feet on the ground and the moon in orbit."),
("what is the capital of australia","the capital of australia is canberra."),
("what is the largest planet","jupiter is the largest planet in our solar system."),
("what is the closest star","the sun is the closest star to earth."),
("how many legs does a spider have","a spider has eight legs."),
("what sound does a dog make","a dog barks."),
("what sound does a cat make","a cat meows."),
("what is the opposite of hot","the opposite of hot is cold."),
("what is the opposite of big","the opposite of big is small."),
("what is the opposite of fast","the opposite of fast is slow."),
("what is the opposite of up","the opposite of up is down."),
("what is the opposite of day","the opposite of day is night."),
("what colour do you get mixing blue and yellow","blue and yellow paint mix to make green."),
("how many sides does a triangle have","a triangle has three sides."),
("how many sides does a square have","a square has four equal sides."),
("what is a computer","a computer is a machine that follows instructions to process information. it has a processor, memory, storage and input and output devices."),
("what is software","software is the set of programs and instructions that tell a computer what to do."),
("what is hardware","hardware is the physical parts of a computer: the processor, memory, disk, screen and keyboard."),
("what is the internet","the internet is a worldwide network of computers that exchange data using shared protocols like tcp and ip."),
("what is an email","an email is a message sent electronically over a network to an address, like a letter delivered by computer."),
("what is a password","a password is a secret word or phrase used to prove who you are when signing in. never share it."),
("how do i stay safe online","use strong unique passwords, turn on two factor authentication, and be careful with links and attachments from strangers."),
("what is electricity","electricity is the flow of electric charge, usually electrons moving through a wire."),
("what is a battery","a battery stores chemical energy and turns it into electrical energy when a circuit is connected."),
("why do we sleep","sleep lets the body and brain recover, repair and organise memories."),
("what should i eat to be healthy","eat a mix of vegetables, fruit, grains, protein and water, and go easy on sugar and salt."),
("how much water should i drink","most adults need roughly two litres of water a day, more when it is hot or they exercise."),
("what is exercise good for","exercise strengthens the heart and muscles, improves mood and helps you sleep."),
]

# ---------- command help table ----------
COMMANDS = [
("help","list every shell command"),("echo","print text back to the terminal"),
("mem","show memory use"),("progs","list built in programs"),
("run","run a program by name"),("ls","list files and folders"),
("cat","print a file"),("write","write text into a file"),
("rm","delete a file"),("mkdir","make a folder"),
("ledger","show or export the hash chained ledger"),
("net","show or switch the network"),("ping","test a network address"),
("dns","look up a name"),("http","fetch a web page as text"),
("train","train the ai inside the os"),("theme","change the gui theme"),
("save","save state to the disk"),("disk","show state disk information"),
("version","show the os version"),("clear","clear the terminal"),
("halt","save state and shut down"),("reboot","save state and restart"),
("ai","ask the ai assistant"),("asm","assemble a small program"),
]
for name, desc in COMMANDS:
    QA.append((f"what does {name} do", f"the {name} command will {desc}. type help for the full list."))
    QA.append((f"how do i use {name}", f"type {name} in the terminal. it will {desc}."))

# ---------- programs ----------
PROGRAMS = [
("terminal","type commands and read output"),("browser","fetch and read web pages"),
("editor","write and save text files"),("files","browse files and folders"),
("qpu12","run the grover search simulation"),("ledger","inspect the hash chained log"),
("settings","change theme, network and ai options"),("about","see version and system information"),
]
for name, desc in PROGRAMS:
    QA.append((f"what is the {name} program", f"the {name} program lets you {desc}. open it from the dock."))
    QA.append((f"how do i open {name}", f"click the {name} icon in the dock, or type run {name} in the terminal."))

# ---------- paraphrase wrappers ----------
QFORMS = ["Q: {q}?\nA: {a}\n", "user: {q}\nai: {a}\n",
          "question: {q}?\nanswer: {a}\n", "Q: {q}\nA: {a}\n"]
PREFIX = ["", "please tell me, ", "can you tell me, ", "i want to know, "]

def qa_block(q, a):
    form = rng.choice(QFORMS)
    qq = rng.choice(PREFIX) + q if rng.random() < 0.25 else q
    return form.format(q=qq, a=a)

# ---------- explanatory paragraphs (authored templates) ----------
TOPICS = {
"the ledger": "the ledger is the memory of aios. every boot, program run, file change, theme change and training run appends an entry. each entry contains the hash of the entry before it, forming a chain. to verify the ledger, recompute every hash from the first entry and check that each link matches. if any entry was edited, the chain breaks at that point.",
"the network stack": "aios talks to the network through an emulated ethernet card. the driver sends and receives frames. above it sit arp, ip, icmp, udp and tcp. dhcp asks for an address, dns turns names into numbers, and http fetches pages. the browser and the ping command use the same stack, and the whole network can be switched off in settings.",
"self training": "the ai inside aios can keep learning. a small network trains on text stored in the os, its loss is printed in the ai window, and the weights are saved to the state disk. after reboot the weights are loaded again and training continues from where it stopped. the loss should fall over time, which is the proof that learning is real.",
"the gui": "the desktop is drawn into a framebuffer by a compositor. windows are rounded rectangles with glass shading and shadows. the dock holds program icons, the top bar shows the system name, network state and clock, and widgets show the time, training loss and network. themes change the colours, and the choice is saved.",
"the filesystem": "files live on the state disk in a simple filesystem. you can create, read, write and delete files and make folders. the editor saves notes, the ledger records changes, and everything survives reboot. keeping state on its own disk means the boot iso stays read only and clean.",
"qpu12": "qpu12 simulates twelve qubits on a normal processor. four qubits hold the search register, so the grover search covers sixteen candidates. an oracle marks the target, diffusion amplifies it, and measurement usually returns the marked state. it is a teaching tool and a benchmark, not quantum hardware.",
"the virtual computer": "a virtual computer is software that pretends to be hardware. qemu emulates a cpu, memory, disk, network card and screen. aios boots inside it exactly as it would on a real pc, which makes testing safe and repeatable. the long term goal is our own virtual computer hosting aios.",
"security": "aios signs its ledger with a fresh session key made at boot. no private key is baked into the iso. the network has an off switch, programs run in a vm or at low privilege, and state changes are recorded. young systems should still be treated carefully and kept away from secrets.",
}
def para_block():
    name, text = rng.choice(list(TOPICS.items()))
    heads = [f"about {name}:\n", f"notes on {name}.\n", f"{name} explained.\n", ""]
    return rng.choice(heads) + text + "\n"

# ---------- arithmetic / counting / spelling (generated, exact) ----------
WORDS = ["apple","river","stone","cloud","garden","window","bridge","market",
"forest","silver","orange","planet","rocket","tiger","ocean","mountain",
"library","computer","keyboard","morning","evening","winter","summer","thunder"]
def arith_block():
    a, b = rng.randint(2, 99), rng.randint(2, 99)
    op = rng.choice(["plus","minus","times"])
    if op == "plus": r = a + b
    elif op == "minus":
        if b > a: a, b = b, a
        r = a - b
    else:
        a, b = rng.randint(2, 12), rng.randint(2, 12); r = a * b
    return qa_block(f"what is {a} {op} {b}", f"{a} {op} {b} is {r}.")
def spell_block():
    w = rng.choice(WORDS)
    return qa_block(f"how do you spell {w}", f"{w} is spelled {' '.join(w)}.")
def count_block():
    n = rng.randint(3, 20)
    return qa_block(f"count to {n}", ", ".join(str(i) for i in range(1, n+1)) + ".")
def days_block():
    days = ["monday","tuesday","wednesday","thursday","friday","saturday","sunday"]
    i = rng.randrange(7)
    return qa_block(f"what day comes after {days[i]}", f"{days[(i+1)%7]} comes after {days[i]}.")

# ---------- dialogue snippets ----------
def dialogue_block():
    (q1,a1),(q2,a2) = rng.sample(QA, 2)
    return f"user: {q1}?\nai: {a1}\nuser: {q2}?\nai: {a2}\n"

# ---------- build ----------
def main(target=2_600_000):
    blocks = []
    # seed with v1 qa corpus if present (authored for this project)
    v1 = os.path.join(HERE, "..", "..", "ai-core", "corpus", "corpus_qa.txt")
    if os.path.exists(v1):
        txt = open(v1, encoding="utf-8", errors="ignore").read()
        blocks.append(txt); blocks.append(txt)
    allqa = QA + GENERAL
    size = sum(len(b) for b in blocks)
    while size < target:
        r = rng.random()
        if r < 0.55:
            q, a = rng.choice(allqa); b = qa_block(q, a)
        elif r < 0.65: b = para_block()
        elif r < 0.75: b = arith_block()
        elif r < 0.82: b = dialogue_block()
        elif r < 0.88: b = spell_block()
        elif r < 0.94: b = count_block()
        else: b = days_block()
        blocks.append(b); size += len(b)
    rng.shuffle(blocks)
    text = "\n".join(blocks)
    text = "".join(c if 9 <= ord(c) < 128 else " " for c in text)
    out = os.path.join(HERE, "corpus.txt")
    open(out, "w").write(text)
    print(f"corpus bytes={len(text)} qa_pairs={len(allqa)} sha256={hashlib.sha256(text.encode()).hexdigest()}")

if __name__ == "__main__":
    main()
