# AIOS terminal — one session, console vs terminal

- **Console** = guest COM1 + guest shell (`shell_cmd` in `src/kernel.c`), also shown in guest GUI Terminal window. Authoritative command set/history/output.
- **Terminal** = host xterm.js-grade view/input (`site/aios-terminal.js`) bridged to that same COM1 session. There is no separate serial console and no divergent host command set: typed/API/chip commands go to the guest shell when running.
- Host-only capabilities (SmolLM2 `llm`, GitHub `update`, `pkg`, audit/admin/model/status/cpu/own) are guest commands too: guest emits OSC777 `AIOS_HOST;<cmd>`; host executes the capability and renders result into the same surface/session.
- Features: ANSI SGR colour/bold, 5000-line scrollback, search (Ctrl+F), clickable links, copy-all/copy-on-select, paste, resize cols×rows, persistent history, Tab completion, Ctrl+A/E/U/W/R/L/C, PageUp/Down.
- Actual xterm.js: `package.json` pins `@xterm/xterm` + fit/search/web-links addons; `npm install && npm run vendor:xterm` vendors dist+hashes into `site/vendor/xterm/` for offline/PWA (no CDN). Until vendored, built-in equivalent above is used — honestly not literal xterm.js yet.
- Update: in-terminal `update` pulls GitHub main assets incl. terminal/vm-worker/package/vendor tool; deploy/push still approval-gated.

## Compute tiers (who computes what)
- **Browser (AI's/user's device)**: WASM x86 emulator + renderer + terminal + SmolLM2 WebGPU/WASM. This is the interactive computer; guest RAM 256MiB (browser build), ~29 MIPS measured local Node.
- **Cloudflare**: delivery/cache, Workers routing/shards/AI burst, Durable Object session prototype. 128MB isolate cap — 256MiB guest does NOT fit there; edge build stays 64MiB (`AIOS_RAM_MB=64`).
- **Colab**: consent-gated heavy training/builds (~12GB+T4, one Google login, interactive only, no server/SSH/keepalive). Jobs/data out, verified results back into AIOS; RAM/GPU do not transfer.
- AI using AIOS does not remove compute need: the browser/device running it supplies CPU/RAM; Colab/Cloudflare only offload bounded/heavy work.
