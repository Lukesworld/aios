# AIOS host + portable boot bundle

Two ways to boot AIOS, plus where QEMU fits.

## 1. Just boot it (GUI window, one command / double-click)
- Linux/macOS: `./run-aios.sh`
- Windows: double-click `run-aios.bat`
- Needs QEMU installed (`qemu-system-x86_64`); scripts auto-find the
  workspace QEMU, a bundled binary next to the script, Program Files,
  or PATH. `AIOS_QEMU` / `AIOS_RAM` override.
- Boots `runtime/aios.iso`, persistent `runtime/state.img` (created 1MiB
  if missing — ledger, weights, files and programs survive reboots),
  GUI window + serial shell in the terminal, e1000 user-net (DHCP/NAT).
  Ctrl-A X quits QEMU from the serial console.

## 2. Self-running, self-serving host (headless)
- `./aios-host.sh` (or `python3 aios-host.py serve [--port 18765]
  [--ram 160] [--max-restarts 5]`)
- QEMU headless (TCG, 160MB guest), serial shell over Unix socket,
  health monitor + bounded auto-restart on crash/halt, state-disk
  snapshots with SHA-256 manifests in `backups/`, logs in `logs/`.
- Localhost-only API (127.0.0.1, no public exposure):
  - `GET /` status page · `GET /status` JSON · `GET /ledger` JSON
  - `POST /command {"command":"help"}` — allowlist only: `help`, `mem`,
    `ledger export`, `net status`, `disk`, `ls`, `train N` (N≤2000),
    `halt` (monitor auto-restarts), `restart`
  - `POST /snapshot` — snapshot state disk now; `GET /backups`, `/events`, `/metrics`; `/` live dashboard
- `aios-host.service` is an optional systemd user unit. It is NOT
  installed/enabled; that needs Ben's explicit yes.
- One instance only (lock file). Ctrl-C / SIGTERM = snapshot + graceful
  guest halt + clean QEMU exit.

## Portable bundle plan
Ship a folder/zip: `run-aios.sh`, `run-aios.bat`, `aios-host.py`,
`aios-host.sh`, `runtime/aios.iso`, `runtime/state.img` (or let scripts
create it), `README.md`, `DESIGN-SELF-HOSTING.md`. User installs QEMU
once (one package / one Windows installer), then one command or
double-click boots AIOS anywhere.

### QEMU licensing — check before bundling binaries
Do NOT bundle a QEMU binary in the zip without licence compliance:
QEMU is GPLv2 (with LGPL components); SeaBIOS is LGPLv3; bundled
firmware/ROMs have their own licences. Redistributing binaries requires
including licence texts/notices and offering corresponding source.
Safest bundle: scripts + ISO only, QEMU installed separately by the
user. If a truly standalone bundle is wanted, do a proper licence
review first (QEMU COPYING, SeaBIOS, iPXE ROMs — note the scripts pass
`romfile=` to skip the e1000 option ROM).

## Boot paths — where AIOS runs
- **QEMU (proven)**: SeaBIOS → El Torito ISO → kernel. GUI + serial.
  This is the verified path today.
- **Real PC, BIOS/CSM (in principle, UNVERIFIED)**: ISO needs no QEMU
  on real hardware. Write ISO to USB (e.g. `dd`/Rufus DD mode) or burn
  CD, boot with legacy BIOS/CSM enabled, state disk needs a real ATA/
  IDE-mode disk — persistence on arbitrary real hardware is unproven.
- **UEFI (gap)**: most modern PCs default to UEFI-only. AIOS has no
  UEFI bootloader yet (needs EFI stub + GOP framebuffer). Until then:
  enable CSM/legacy boot, or use a VM.
- **VirtualBox / VMware (expected, UNVERIFIED)**: attach ISO as CD,
  1MiB+ raw/VDI disk as IDE, Intel PRO/1000 (e1000) NIC, BIOS firmware
  (not EFI). Should behave like QEMU; not yet tested.
- **Android emulator apps (limited)**: phone QEMU ports (e.g. Limbo,
  QEMU via Termux) can in principle boot the ISO — x86 TCG emulation on
  ARM is slow, GUI/input is awkward, state-disk persistence varies by
  app. Demo-grade only; not a primary path. Ben's moto g06 could try
  Termux QEMU, expect slow boot.
- **Nested/self-hosted**: see DESIGN-SELF-HOSTING.md tiers.
