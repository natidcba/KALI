# KALI

A personal AI assistant that pairs an Android phone with authorised Windows PCs and controls them through a small set of **typed, permissioned, audited tools** - never an arbitrary shell.

> **Status: v0.3.** Backend + phone web app + PC voice mode + file transfer + discovery + power switch - 335 automated tests incl. a real-browser end-to-end.
> **Not done:** native Android app/APK (needed for screen-off listening), anything verified on real Windows/Android, tray/dashboard, camera recognition. Read [`docs/BUILD_STATUS.md`](docs/BUILD_STATUS.md) first - it lists everything finished and everything left.

```
phone web app (apps/web) --signed HTTPS--> control plane <--outbound WebSocket-- PC agent
                       commands are signed by the phone and verified by the agent, so the router can't forge them
```

## Try it
See [`docs/QUICKSTART.md`](docs/QUICKSTART.md). Tests: `scripts/run_tests.sh` (Python 3.11+, `cryptography`).

## Layout
| Path | What |
|---|---|
| `packages/protocol` | crypto/signing, tool registry, envelopes, WebSocket framing, signed client, phone simulator, OpenAPI, signing vectors |
| `services/control_plane` | pairing, auth, presence, sessions, routing, audit, AI planner |
| `services/windows_agent` | executor (local policy gate), tools, file index/organizer, transport, CLI |
| `apps/web` | the phone app (PWA): served by the control plane at `/app/`; Node tests in `apps/web/test` |
| `apps/mobile` | native Flutter app: **not built** |
| `docs/` | original spec + `BUILD_STATUS.md`, `SECURITY_STATUS.md`, `QUICKSTART.md` |
