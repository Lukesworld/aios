# AI Presence (Ben, 17 Dec 2026)
Human-like always-on AI in AIOS site: moving avatar + AI cursor over desktop,
click avatar opens live decision feed + always-on tasks.
Multimodal: voice (SpeechRecognition + spoken reply), text, touch/trackpad,
image/video upload preview+metadata, camera vision (local only).
Decisions derive from real AIOSAgent.status() when machine live.
Files: ai-presence.js (integrated in index.html), ai-presence-test.mjs,
ai-presence-proof.png. Deploy: needs worker route for /ai-presence.js +
index update (state exact approval cards before deploy; not deployed here).
Honest: vision is local preview/metadata, no cloud model; voice depends on browser.
