# KALI v0.3 review notes — 2026-12-09

## Changes made
- Fixed TLS certificate generation: the local CA and server leaf now include Subject Key Identifier (SKI) and Authority Key Identifier (AKI) extensions. Python 3.13/OpenSSL rejected the prior generated CA with `Missing Authority Key Identifier`; the remote TLS tests now pass.
- Corrected the security inventory from 11 to 19 registered typed tools. The source registry and handler table both contain 19 tools.
- Updated build-status documentation to reflect this review runtime and its test skips.

## Tests rerun
- PC agent: 143 discovered; 139 passed, 4 Windows-only DPAPI tests skipped.
- Control plane: 84 passed.
- Web client: 53 passed (Node 22).
- Protocol artifact checks: 4 passed.
- Integration: 32 passed.
- Discovery: 8 passed.
- Remote TLS: 8 passed after certificate fix.
- CLI end-to-end: 2 passed.
- Browser end-to-end: 1 skipped because Playwright/Chromium is unavailable in this runtime.

Total: 330 passed, 5 skipped. The full combined runner exceeded the execution window in this environment, so suites were run individually.

## Remaining limitations (not claimed as completed)
- No native Android app/APK or screen-off listening.
- No real Windows validation, DPAPI verification, installer, or tray UI.
- No real Android/microphone/speaker testing.
- No camera recognition pipeline.
- Known security gaps in `SECURITY_STATUS.md` remain, including unencrypted control-plane history/memory at rest and unencrypted transfer contents through the control plane.

## Recommended next engineering milestone
Build the native Android client against the existing protocol contract, then run Windows CI and physical-device acceptance tests before any public deployment. Do not expose the current custom HTTP/WebSocket server to the public internet until the documented transport and storage gaps are addressed.
