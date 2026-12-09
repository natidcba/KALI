# Native Flutter app — v0.4 foundation

**Status: UI foundation added; not yet compiled on a developer machine or tested on a physical Android device. No APK is published.**

The existing phone client remains the web app in `apps/web`. The new Flutter source is in `native/` and contains the black-and-gold Home, Devices, Activity, and Settings navigation plus a widget test. It is deliberately labelled as a preview: pairing, device commands, file access, microphone capture, and voice activation are not active yet.

## Next implementation steps
1. Set up Flutter CI and keep analyzer/widget tests green.
2. Port canonical JSON and Ed25519 signing from the web reference and reproduce every case in `packages/protocol/examples/signing_vector.json` byte-for-byte.
3. Add Android Keystore-backed key management only after verifying provider support on the target device.
4. Implement signed API requests, pairing proof, fingerprint pinning, and verified command results.
5. Add push-to-talk with explicit microphone permission and visible recording state.
6. Test pairing and command flows with the Windows agent and on the Galaxy A31 before producing a release APK.

## Protocol references
- `packages/protocol/openapi.yaml` — generated API contract.
- `packages/protocol/examples/signing_vector.json` — canonical JSON, Ed25519 signatures, pairing proof, and request-signing vectors.
- `apps/web/public/js/crypto.js` and `apps/web/public/js/api.js` — reference implementation to port, not replace.

**Security contract:** Ed25519 keys; every request signed; commands signed by the phone; results verified against the PC key pinned at pairing; fingerprints compared on both screens; AI output remains proposals only. Do not introduce a parallel signing protocol.
