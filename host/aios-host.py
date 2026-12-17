#!/usr/bin/env python3
"""AIOS outer host: self-running, self-serving QEMU wrapper (stdlib only).

Launches AIOS ISO + state disk headless in QEMU (TCG), controls the guest
over its serial shell via a Unix socket, serves a localhost-only status
page + JSON API, health-monitors the guest and auto-restarts it (bounded)
on crash/halt, and snapshots the state disk with SHA-256 manifests.

Bind: 127.0.0.1 only. No public exposure. One instance (lock file).
Usage: aios-host.py serve [--port 18765] [--ram 160] [--max-restarts 5]
       aios-host.py snapshot        # offline snapshot of runtime/state.img
"""
import argparse, hashlib, json, os, re, shutil, signal, socket, subprocess
import sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST_DIR = os.path.dirname(os.path.abspath(__file__))
RUNTIME = os.path.join(HOST_DIR, "runtime")
BACKUPS = os.path.join(HOST_DIR, "backups")
LOGS = os.path.join(HOST_DIR, "logs")
ISO = os.path.join(RUNTIME, "aios.iso")
STATE = os.path.join(RUNTIME, "state.img")
SERIAL_SOCK = os.path.join(RUNTIME, "serial.sock")
MON_SOCK = os.path.join(RUNTIME, "monitor.sock")
LOCK = os.path.join(RUNTIME, "host.lock")

ALLOW_EXACT = {"help", "mem", "ledger export", "net status", "disk", "ls"}
TRAIN_RE = re.compile(r"^train (\d{1,5})$")
TRAIN_MAX = 2000


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def log(msg):
    line = "%s %s" % (time.strftime("%Y-%m-%dT%H:%M:%S%z"), msg)
    print(line, flush=True)
    try:
        with open(os.path.join(LOGS, "host.log"), "a") as f:
            f.write(line + "\n")
    except OSError:
        pass


def find_qemu():
    """Return (binary, env, extra_args). Prefer env override, then the
    workspace-extracted QEMU, then PATH."""
    env = dict(os.environ)
    cand = os.environ.get("AIOS_QEMU")
    root = os.path.expanduser("~/workspace/tools/qemu-root")
    if not cand and os.path.exists(os.path.join(root, "usr/bin/qemu-system-x86_64")):
        cand = os.path.join(root, "usr/bin/qemu-system-x86_64")
        env["LD_LIBRARY_PATH"] = (root + "/usr/lib/x86_64-linux-gnu:" +
                                  root + "/lib/x86_64-linux-gnu")
        env["QEMU_MODULE_DIR"] = root + "/usr/lib/x86_64-linux-gnu/qemu"
        return cand, env, ["-L", root + "/usr/share/qemu",
                           "-L", root + "/usr/share/seabios"]
    if not cand:
        cand = shutil.which("qemu-system-x86_64")
    if not cand:
        raise SystemExit("qemu-system-x86_64 not found (set AIOS_QEMU)")
    return cand, env, []


def snapshot(reason):
    """Copy state disk to backups/ with a SHA-256 manifest. Returns dict."""
    os.makedirs(BACKUPS, exist_ok=True)
    ts = time.strftime("%Y%m%d-%H%M%S")
    dest = os.path.join(BACKUPS, "state-%s-%s.img" % (ts, reason))
    shutil.copyfile(STATE, dest)
    meta = {"file": os.path.basename(dest), "reason": reason,
            "bytes": os.path.getsize(dest), "sha256": sha256(dest),
            "iso_sha256": sha256(ISO) if os.path.exists(ISO) else None,
            "time": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    with open(dest + ".json", "w") as f:
        json.dump(meta, f, indent=2)
    log("snapshot %s sha256=%s" % (meta["file"], meta["sha256"][:16]))
    return meta


class Guest:
    """One QEMU instance + serial shell channel + health/restart policy."""

    def __init__(self, ram_mb=160, max_restarts=5):
        self.ram_mb = ram_mb
        self.max_restarts = max_restarts
        self.proc = None
        self.serial = None
        self.buf = b""
        self.cond = threading.Condition()
        self.ready = False
        self.boot_count = 0
        self.restarts = 0
        self.started_at = None
        self.last_output_at = None
        self.want_running = True
        self.halted = False  # guest CPU halted but QEMU process still alive
        self.cmd_lock = threading.Lock()
        self.ledger_cache = ""
        self._reader = None

    # -- lifecycle ------------------------------------------------------
    def start(self):
        qemu, env, extra = find_qemu()
        for s in (SERIAL_SOCK, MON_SOCK):
            try:
                os.unlink(s)
            except FileNotFoundError:
                pass
        args = [qemu, "-machine", "accel=tcg", "-m", str(self.ram_mb),
                "-cdrom", ISO,
                "-drive", "file=%s,format=raw,if=ide,index=0" % STATE,
                "-netdev", "user,id=n0", "-device", "e1000,netdev=n0,romfile=",
                "-chardev", "socket,id=ser0,path=%s,server=on,wait=off" % SERIAL_SOCK,
                "-serial", "chardev:ser0",
                "-monitor", "unix:%s,server,nowait" % MON_SOCK,
                "-display", "none"] + extra
        self.proc = subprocess.Popen(args, env=env, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT)
        self.started_at = time.time()
        self.ready = False
        self.halted = False
        with self.cond:
            self.buf = b""
        # connect to serial socket (QEMU creates it)
        deadline = time.time() + 15
        while time.time() < deadline:
            try:
                self.serial = socket.socket(socket.AF_UNIX)
                self.serial.connect(SERIAL_SOCK)
                break
            except OSError:
                if self.proc.poll() is not None:
                    raise RuntimeError("QEMU exited early rc=%s" % self.proc.returncode)
                time.sleep(0.2)
        else:
            raise RuntimeError("serial socket never appeared")
        self.serial.settimeout(0.5)
        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()
        self.boot_count += 1
        log("guest started pid=%d boot#%d ram=%dMB" %
            (self.proc.pid, self.boot_count, self.ram_mb))

    def _read_loop(self):
        ser_log = open(os.path.join(LOGS, "serial.log"), "ab", buffering=0)
        while self.want_running and self.serial is not None:
            try:
                data = self.serial.recv(8192)
            except socket.timeout:
                if self.proc and self.proc.poll() is not None:
                    break
                continue
            except OSError:
                break
            if not data:
                break
            ser_log.write(data)
            with self.cond:
                self.buf += data
                if b"READY" in self.buf:
                    self.ready = True
                if b"halting" in data:
                    self.halted = True
                self.last_output_at = time.time()
                self.cond.notify_all()
        ser_log.close()

    def wait_ready(self, timeout=60):
        deadline = time.time() + timeout
        with self.cond:
            while not self.ready and time.time() < deadline:
                if self.proc and self.proc.poll() is not None:
                    return False
                self.cond.wait(0.5)
        return self.ready

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def stop(self, graceful=True):
        if self.alive():
            if graceful:
                try:
                    self.command("halt", timeout=5)
                except Exception:
                    pass
                try:
                    self.proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
            if self.alive():
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    self.proc.wait(timeout=5)
        if self.serial:
            try:
                self.serial.close()
            except OSError:
                pass
            self.serial = None
        log("guest stopped rc=%s" % (self.proc.returncode if self.proc else None))

    def restart(self, reason):
        log("restarting guest: %s" % reason)
        try:
            snapshot("pre-restart")
        except OSError as e:
            log("snapshot failed: %s" % e)
        self.stop(graceful=True)
        time.sleep(1)
        self.start()
        ok = self.wait_ready(60)
        log("restart ready=%s" % ok)
        return ok

    # -- serial command -------------------------------------------------
    def command(self, cmd, timeout=20):
        """Send one shell line; return output up to next prompt/OK."""
        with self.cmd_lock:
            if not self.alive() or self.serial is None:
                raise RuntimeError("guest not running")
            with self.cond:
                start = len(self.buf)
            self.serial.sendall(cmd.encode() + b"\n")
            deadline = time.time() + timeout
            with self.cond:
                while time.time() < deadline:
                    chunk = self.buf[start:]
                    # shell ends a command with OK then prompt AIOS>
                    if chunk.count(b"AIOS>") >= 1 and b"OK" in chunk:
                        break
                    if b"halting" in chunk:
                        break
                    if self.proc.poll() is not None:
                        break
                    self.cond.wait(0.3)
                out = self.buf[start:]
            return out.decode(errors="replace")

    # -- health monitor -------------------------------------------------
    def monitor_loop(self):
        while self.want_running:
            time.sleep(2)
            if not self.want_running:
                break
            exited = self.proc is not None and self.proc.poll() is not None
            if exited or (self.halted and self.alive()):
                why = "exited rc=%s" % self.proc.returncode if exited else "halted"
                if self.restarts >= self.max_restarts:
                    log("guest %s; restart budget exhausted (%d)"
                        % (why, self.max_restarts))
                    self.want_running = False
                    break
                self.restarts += 1
                log("guest %s; auto-restart %d/%d"
                    % (why, self.restarts, self.max_restarts))
                try:
                    self.restart("auto-crash")
                except Exception as e:
                    log("auto-restart failed: %s" % e)

    def status(self):
        return {
            "guest_alive": self.alive(),
            "guest_ready": self.ready,
            "pid": self.proc.pid if self.proc else None,
            "boot_count": self.boot_count,
            "auto_restarts": self.restarts,
            "max_restarts": self.max_restarts,
            "uptime_s": round(time.time() - self.started_at, 1) if self.started_at else None,
            "ram_mb": self.ram_mb,
            "iso_bytes": os.path.getsize(ISO) if os.path.exists(ISO) else None,
            "iso_sha256": sha256(ISO) if os.path.exists(ISO) else None,
            "state_bytes": os.path.getsize(STATE) if os.path.exists(STATE) else None,
            "state_sha256": sha256(STATE) if os.path.exists(STATE) else None,
            "serial_tail": self.buf[-2000:].decode(errors="replace"),
        }


GUEST = None

DASHBOARD = """<!doctype html><meta charset=utf-8><title>AIOS host</title>
<style>body{font-family:system-ui;background:#0b1020;color:#e8ecff;margin:2rem}
.card{background:#151c38;border-radius:14px;padding:1rem 1.2rem;margin:1rem 0}
button{background:#3b5bff;color:#fff;border:0;border-radius:8px;padding:.5rem .9rem;margin:.2rem;cursor:pointer}
pre{white-space:pre-wrap;background:#05070f;padding:1rem;border-radius:10px;max-height:40vh;overflow:auto}
.ok{color:#5ee07a}.bad{color:#ff6b6b}</style>
<h1>AIOS — self-running, self-serving host</h1>
<div class=card id=status>loading…</div>
<div class=card><h3>Commands (allowlisted)</h3>
<button onclick=cmd('help')>help</button><button onclick=cmd('mem')>mem</button>
<button onclick=cmd('net status')>net status</button>
<button onclick=cmd('ledger export')>ledger export</button>
<button onclick=cmd('train 200')>train 200</button>
<button onclick=cmd('restart')>restart</button>
<button onclick=snap()>snapshot</button>
<pre id=out></pre></div>
<div class=card><h3>Serial tail</h3><pre id=serial></pre></div>
<p>API: <a href=/status>/status</a> <a href=/ledger>/ledger</a>
<a href=/backups>/backups</a> <a href=/events>/events</a>
<a href=/metrics>/metrics</a> · localhost only</p>
<script>
async function refresh(){const s=await(await fetch('/status')).json();
document.getElementById('status').innerHTML=
`Guest <b class=${s.guest_alive?'ok':'bad'}>${s.guest_alive?'alive':'down'}</b> · `+
`ready <b class=${s.guest_ready?'ok':'bad'}>${s.guest_ready}</b> · boot #${s.boot_count} · `+
`auto-restarts ${s.auto_restarts}/${s.max_restarts} · uptime ${s.uptime_s}s · RAM ${s.ram_mb}MB<br>`+
`ISO ${s.iso_bytes}B sha256 ${(s.iso_sha256||'').slice(0,16)}… · state ${s.state_bytes}B`;
document.getElementById('serial').textContent=s.serial_tail;}
async function cmd(c){const r=await fetch('/command',{method:'POST',
headers:{'Content-Type':'application/json'},body:JSON.stringify({command:c})});
document.getElementById('out').textContent=JSON.stringify(await r.json(),null,2);refresh();}
async function snap(){const r=await fetch('/snapshot',{method:'POST',body:'{}'});
document.getElementById('out').textContent=JSON.stringify(await r.json(),null,2);}
refresh();setInterval(refresh,3000);
</script>"""


def allowed(cmd):
    cmd = cmd.strip()
    if cmd in ALLOW_EXACT or cmd in ("halt", "restart"):
        return cmd
    m = TRAIN_RE.match(cmd)
    if m and int(m.group(1)) <= TRAIN_MAX:
        return cmd
    return None


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, indent=2).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/status":
            self._send(200, GUEST.status())
        elif self.path == "/ledger":
            try:
                out = GUEST.command("ledger export", timeout=15)
                GUEST.ledger_cache = out
                lines = [l for l in out.splitlines() if l.startswith("LEDGER")]
                self._send(200, {"entries": lines, "count": len(lines), "raw": out})
            except Exception as e:
                self._send(503, {"error": str(e)})
        elif self.path == "/backups":
            items = []
            if os.path.isdir(BACKUPS):
                for name in sorted(os.listdir(BACKUPS)):
                    if name.endswith(".img.json"):
                        try:
                            items.append(json.load(open(os.path.join(BACKUPS, name))))
                        except (OSError, ValueError):
                            pass
            self._send(200, {"backups": items, "count": len(items)})
        elif self.path == "/events":
            try:
                lines = open(os.path.join(LOGS, "host.log")).read().splitlines()[-50:]
            except OSError:
                lines = []
            self._send(200, {"events": lines})
        elif self.path == "/metrics":
            s = GUEST.status()
            txt = ("aios_guest_alive %d\naios_guest_ready %d\n"
                   "aios_boot_count %d\naios_auto_restarts %d\n"
                   "aios_uptime_seconds %s\naios_iso_bytes %s\n"
                   "aios_state_bytes %s\n"
                   % (s["guest_alive"], s["guest_ready"], s["boot_count"],
                      s["auto_restarts"], s["uptime_s"] or 0,
                      s["iso_bytes"] or 0, s["state_bytes"] or 0))
            self._send(200, txt, "text/plain")
        elif self.path in ("/", "/index.html"):
            self._send(200, DASHBOARD, "text/html; charset=utf-8")
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            req = json.loads(raw or b"{}")
        except ValueError:
            req = {}
        if self.path == "/snapshot":
            try:
                self._send(200, snapshot("api"))
            except OSError as e:
                self._send(500, {"error": str(e)})
            return
        if self.path != "/command":
            self._send(404, {"error": "not found"})
            return
        cmd = allowed(str(req.get("command", "")))
        if cmd is None:
            self._send(403, {"error": "command not allowlisted",
                             "allow": sorted(ALLOW_EXACT) +
                             ["train N<=%d" % TRAIN_MAX, "halt", "restart"]})
            return
        try:
            if cmd == "restart":
                ok = GUEST.restart("api")
                self._send(200, {"command": cmd, "ready": ok,
                                 "boot_count": GUEST.boot_count})
            elif cmd == "halt":
                # graceful halt; monitor will auto-restart (bounded) --
                # that is the self-running contract. Use host stop to end.
                out = GUEST.command("halt", timeout=8)
                self._send(200, {"command": cmd, "output": out,
                                 "note": "monitor auto-restarts guest (bounded)"})
            else:
                timeout = 30 if cmd.startswith("train") else 15
                out = GUEST.command(cmd, timeout=timeout)
                self._send(200, {"command": cmd, "output": out})
        except Exception as e:
            self._send(503, {"error": str(e)})

    def log_message(self, fmt, *args):
        log("http %s" % (fmt % args))


def serve(port, ram, max_restarts):
    global GUEST
    for d in (RUNTIME, BACKUPS, LOGS):
        os.makedirs(d, exist_ok=True)
    if not os.path.exists(ISO) or not os.path.exists(STATE):
        raise SystemExit("runtime/aios.iso and runtime/state.img required")
    # single instance lock
    if os.path.exists(LOCK):
        try:
            old = int(open(LOCK).read().strip())
            os.kill(old, 0)
            raise SystemExit("host already running pid=%d" % old)
        except (ValueError, ProcessLookupError, PermissionError):
            pass
    with open(LOCK, "w") as f:
        f.write(str(os.getpid()))
    snapshot("host-start")
    GUEST = Guest(ram_mb=ram, max_restarts=max_restarts)
    GUEST.start()
    ready = GUEST.wait_ready(90)
    log("initial boot ready=%s" % ready)
    threading.Thread(target=GUEST.monitor_loop, daemon=True).start()
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    log("serving http://127.0.0.1:%d (localhost only)" % port)

    def shutdown(sig, _frm):
        log("signal %d: shutting down" % sig)
        GUEST.want_running = False
        try:
            snapshot("host-stop")
        except OSError:
            pass
        GUEST.stop(graceful=True)
        threading.Thread(target=srv.shutdown, daemon=True).start()
        try:
            os.unlink(LOCK)
        except OSError:
            pass
        sys.exit(0)

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    try:
        srv.serve_forever()
    finally:
        GUEST.want_running = False
        GUEST.stop(graceful=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--port", type=int, default=18765)
    s.add_argument("--ram", type=int, default=160)
    s.add_argument("--max-restarts", type=int, default=5)
    sub.add_parser("snapshot")
    a = ap.parse_args()
    if a.cmd == "snapshot":
        print(json.dumps(snapshot("cli"), indent=2))
    else:
        serve(a.port, a.ram, a.max_restarts)


if __name__ == "__main__":
    main()
