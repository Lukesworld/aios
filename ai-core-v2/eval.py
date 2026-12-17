#!/usr/bin/env python3
"""Eval: 20 questions (in-domain, general, out-of-domain, arithmetic)
through v1 and v2 REPLs, greedy. Garble heuristic: fraction of words in a
small English wordlist + printable ratio. Honest side-by-side transcript."""
import subprocess, sys, os, re

QUESTIONS = [
 # in-domain OS
 "what is the ledger?", "what is qpu12?", "how do i change the theme?",
 "how do i list files?", "does aios have internet?", "who are you?",
 "why do you garble text?", "how do i run a program?",
 "what is the state disk?", "can qpu12 mine crypto?",
 # general simple english
 "what colour is the sky?", "how many days are in a week?",
 "what is the capital of australia?", "what is gravity?",
 "how many legs does a spider have?",
 # arithmetic / spelling
 "what is 37 plus 48?", "what is 9 times 7?", "how do you spell computer?",
 # out-of-domain
 "who won the football match last night?",
 "explain quantum chromodynamics in detail?",
]
WORDS = set("""the a an is are was were be been it its this that these those i you he she we they
of to in on for with as at by from or and but not no yes if then so than too very can could
will would should do does did done have has had what when where who why how which
ledger hash chained entry entries tampering breaks chain append only previous
qpu12 twelve qubit qubits simulator grover search sixteen candidates quantum hardware
theme settings accent colour color desktop gui window windows dock click open
files file list folder folders state disk saved save reboot boot iso program programs run
internet network tcp http browser page fetch address dhcp dns ping ethernet
ai assistant model trained training weights loss parameters transformer small tiny
sky blue sun days week seven months year capital australia canberra gravity force
spider eight legs plus minus times spell computer garble text limits real
operating system kernel shell terminal command commands help memory""".split())

def ask(repl, weights, questions):
    inp = "/temp 0\n" + "\n".join(questions) + "\n/quit\n"
    r = subprocess.run([repl, weights], input=inp, capture_output=True,
                       text=True, timeout=1800)
    lines = [l for l in r.stdout.splitlines()]
    answers, cur = [], None
    for l in lines:
        if l.startswith("ai> "):
            if cur is not None: answers.append(cur)
            cur = l[4:]
        elif l == "OK":
            if cur is not None: answers.append(cur); cur = None
        elif cur is not None:
            cur += " " + l
    if cur is not None: answers.append(cur)
    # first answer is temp=0.00 banner reply
    answers = [a for a in answers if not a.startswith("temp=")]
    return answers[:len(questions)]

def garble(ans):
    words = re.findall(r"[a-z']+", ans.lower())
    if not words: return 1.0, 0
    known = sum(1 for w in words if w in WORDS or len(w) <= 2)
    return round(1 - known/len(words), 3), len(words)

def main():
    v1_repl = "../ai-core/ai_repl"; v1_w = "../ai-core/weights_int8.bin"
    v2_repl = "./ai_repl"; v2_w = sys.argv[1] if len(sys.argv) > 1 else "weights_int8.bin"
    a1 = ask(v1_repl, v1_w, QUESTIONS)
    a2 = ask(v2_repl, v2_w, QUESTIONS)
    out = ["# ai-core v1 vs v2 eval (greedy, int8 weights)", ""]
    g1 = g2 = 0.0
    for i, q in enumerate(QUESTIONS):
        x = a1[i].strip() if i < len(a1) else "(no answer)"
        y = a2[i].strip() if i < len(a2) else "(no answer)"
        gx, nx = garble(x); gy, ny = garble(y); g1 += gx; g2 += gy
        out += [f"## Q{i+1}: {q}", f"v1 (garble {gx}, {nx} words): {x}",
                f"v2 (garble {gy}, {ny} words): {y}", ""]
    out += [f"mean garble v1={g1/len(QUESTIONS):.3f} v2={g2/len(QUESTIONS):.3f}",
            "garble = fraction of words outside a small english+domain wordlist; crude heuristic, read answers."]
    txt = "\n".join(out)
    os.makedirs("tests", exist_ok=True)
    open("tests/eval_transcript.md", "w").write(txt)
    print(txt)

if __name__ == "__main__":
    main()
