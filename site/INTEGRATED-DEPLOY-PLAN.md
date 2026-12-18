# Ordinate integrated deploy plan — vGPU2 + AI presence + PWA (17 Dec 2026)

## Live gap PROVEN (curl 14:12 AWST)
- Live index references /ai-presence.js (1 match) but route = 404.
- /manifest.webmanifest = 404. PWA not live. Touch/trackpad live.

## Integrated locally
- vgpu2.js 1,940B: browser port retained scene + 32x32 tile dirty-rect +
  change detection (DEBATE winner; native cursor 8,914fps vs 147 v1).
  Node test PROVEN: cursor move = 1 tile painted /475, no-change = 0.
- index.html loads /vgpu2.js before /ai-presence.js (34,061B).
- worker-small.js routes added: /ai-presence.js, /vgpu2.js (5,611B).
- sw.js cache aios-v6, assets += ai-presence.js, vgpu2.js (1,453B).
- PWA: manifest 525B + icon-192 870B + icon-512 5,901B, SW registered scope /.

## Deploy: EXACT approval count = 1 card
deploy-integrated.py packs 7 KV assets (gzip b64) + worker update into ONE
Cloudflare execute. Dry-run PROVEN: payload 33,717B / 117,000 cap.
Run: python3 ~/workspace/aios-site/deploy-integrated.py  (Ben yes first)
Verify after: curl 200 /, /ai-presence.js, /vgpu2.js, /manifest.webmanifest,
/sw.js, icons; headless boot + avatar click; Ben phone touch/PWA install.

## Honest labels
UNVERIFIED: live routes until deploy; phone touch/install; vgpu2.js not yet
driving guest framebuffer (overlay/compositor layer; guest still WASM fb).
No deploy executed by this track, 0 cards spent.
