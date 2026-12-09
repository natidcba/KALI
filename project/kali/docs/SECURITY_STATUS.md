# Security: what is implemented, and what is not

Complements the spec's `SECURITY.md`. Every "enforced" item has an automated test (and most a mutation check).

## Enforced
* **Device-bound identity, no bearer tokens.** Ed25519 keys; every request is signed over method, path+query, device, time, nonce and body hash. Replays (nonce), >60 s skew, wrong key, altered path/body are rejected. Failed-auth rate limiting.
* **Pairing.** One-time 8-char code (40 bits, 120 s TTL, 5 attempts per code, per-IP and global failure limits, HMAC-hashed at rest, never logged). Proof-of-possession of the phone key. The PC owner must approve, choose granted permissions (subset of requested), and **fingerprints are shown on both devices, recomputed locally** so a control plane that swaps keys is detectable. The phone must then confirm. A revoked key can never re-pair.
* **The agent is the authority.** Commands are signed by the *phone* and verified by the *agent* against the phone key it stored at pairing - the control plane cannot forge or alter commands. The agent re-checks phone state, session, scope, per-tool toggle, pause, argument schema, and confirmation. Results are signed by the agent.
* **Confirmation** for medium-risk tools; arguments are frozen at request time (the confirm message carries none), single use, 120 s, bound to command + phone.
* **No arbitrary execution.** Registry of 19 typed tools with `additionalProperties:false` schemas; no shell/script/delete/overwrite tool; apps launch only by owner-set allowlist id with no arguments; shells/interpreters can't be allowlisted. Owner-only settings (roots, apps, toggles, pause, revoke) have no remote tool.
* **File safety.** Approved roots only; canonical-path containment defeats `..`, absolute paths, symlinks/junction escapes, sibling-prefix tricks, NUL; system/credential/app-data locations can't be approved; credential files and hidden/system/link entries never indexed; open limited to safe document/media types; organize never deletes/overwrites, preflights everything, stops on collision, writes a manifest, and undo never overwrites.
* **AI is advisory.** Model output is parsed as untrusted JSON; unknown tools, bad arguments and ungranted scopes are dropped; risk/confirmation come only from the registry; max 3 proposals; a plan is never an execution and success text is built only from verified results.
* **Transport.** Plaintext only on loopback (the server refuses otherwise); TLS 1.2+ supported; agent never listens - it connects out. Local CA and server certificates now include Subject Key Identifier and Authority Key Identifier extensions for compatibility with stricter OpenSSL/Python TLS validation.
* **Audit** records tool names/status, never arguments; secrets are redacted; central metadata stores an argument hash only.

## Not implemented / known gaps
| Gap | Impact |
|---|---|
| Agent key: DPAPI implemented but **unverified** (never run on Windows); POSIX default is file permissions only; `--portable` uses a passphrase (scrypt + AES-GCM, tested) | Until Windows CI passes, treat DPAPI as unproven |
| Chat history and memory stored **unencrypted** in the control plane DB | Anyone with that file/disk can read them. Never audited/logged, deletable, but not encrypted at rest |
| Phone web app key lives in the browser profile (non-extractable WebCrypto key) | Safer than a file, but not hardware-backed; clearing site data forgets the pairing |
| Results pass through the control plane unencrypted (E2E not implemented) | Fine for a control plane you run; do not point agents at a third-party relay |
| Custom HTTP/WebSocket server (not FastAPI/uvicorn) | Less battle-tested; replace before internet exposure |
| File parsers (pypdf, python-docx, ...) run in-process on untrusted files | A hostile file could hang or crash an extraction thread |
| Check-then-use window on file open/move | Rechecked immediately before use and moves are no-overwrite, but not eliminated |
| Tool timeouts do not kill the thread | A stuck tool keeps running after the error is returned |
| Windows-specific paths/attributes/open never executed on Windows | Behaviour on Windows is unverified |
| Rate limits, sessions, replay cache are per-process memory | Reset on restart (sessions ending on restart is intended) |
| Audit logs local and not tamper-evident | |
| No tray/status indicator; no installer; no Android app | Session visibility is console-only |

## Added in v0.2
* Phone web app: strict CSP (no inline script/style, `default-src 'none'`), all dynamic text via `textContent`, results accepted only if signed by the PC key **pinned at pairing** (wrong key / other command / tampered result are discarded), a changed PC fingerprint blocks commands, offline PCs are never queued.
* Static hosting: traversal/hidden/symlink/extension-allowlist tested.
* Settings/history/memory: per-phone isolation, strict validation, memory written only on explicit request, never audited.
* Local CA: name-constrained (OpenSSL-verified), so a leaked CA key cannot impersonate other sites.
* Media tool: fixed URL/URI templates with fully percent-encoded queries.

## Added in v0.3
* **Power switch** is enforced by the control plane per phone (423 `kali_off`), ends sessions on the PCs, and is respected by every client.
* **PC voice mode** trusts whoever can speak to the PC (like a smart speaker). Mitigations: off by default, owner-only switch (no remote tool), 9 low-risk tools only, no confirmation-required tool can ever run, toggles/pause honoured, 10 commands/minute, audited (tool+status, never transcript), self-echo muted. Do not enable it in shared/open spaces.
* **File transfer**: download = indexed files in approved roots only, checksum-verified, size-capped; upload = confirmation showing name/size/destination, `KALI Inbox` only, program/script types blocked, never overwrites (O_EXCL), hash-verified before it appears, bound to the confirming phone, expiring, capped. Contents pass through the control plane unencrypted (see gaps).
* **Discovery** is opt-in and reveals only server name, URL and certificate fingerprint to anyone on the LAN; replies echo the probe nonce, are smaller than the probe, and are rate-limited.
* **Signed results contain no floats** (cross-language signature safety).
