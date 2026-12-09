# KALI Native Android — v0.4 foundation

**Status: Flutter tests and the first Android debug APK build passed in CI. Live paired-PC management is implemented in source; Galaxy A31 installation and end-to-end pairing are still pending.**

## Implemented

- Black-and-gold Flutter navigation and native pairing screen.
- Server-origin and one-time pairing-code inputs.
- Ed25519 proof-of-possession during public pairing-code redemption.
- Pairing status lookup using the pending phone device identity.
- Phone-side confirmation only after the PC owner has approved the request and the user checks the PC and phone fingerprints against the other device.
- Explicit user selection of requested PC permission scopes from the server's actual permission registry; all start unchecked and the PC owner may grant fewer or deny them.
- Signed REST transport matching KALI1: canonical JSON, timestamp, fresh nonce, device ID, and Ed25519 signature.
- HTTPS required for non-loopback server addresses; plaintext is permitted only for local development.
- Ed25519 device seed persisted through `flutter_secure_storage`.

## Security limitations

- The Ed25519 seed is encrypted at rest by the secure-storage plugin, but it is present in app memory while signing. This is **not** a non-exportable hardware-backed Ed25519 Android Keystore key.
- Pairing UI asks for a server origin and one-time code. The server origin and phone device ID are persisted in Android secure storage so the device list can reconnect after the app restarts.
- Permission selection and granted-scope display are implemented. Actual PC command flows and file browsing still need careful UI integration and end-to-end testing.
- The Devices screen now loads active paired PCs from the signed API, displays server-reported online/session state and granted scopes, and provides connect, disconnect, and pairing-revocation controls with confirmation.
- No response-signature verification layer is currently integrated.
- No automatic polling; the user refreshes pairing status manually.
- The PC owner's approval currently happens in the running Windows agent terminal: it displays the phone name, fingerprint and requested scopes, then asks the owner to approve and select permissions. A graphical PC approval dashboard is not implemented yet.

## Not implemented yet

- Galaxy A31 installation and end-to-end tests (the debug APK workflow now generates Android scaffolding and builds an artifact).
- QR scanning, PC discovery, background notifications, microphone capture, push-to-talk, or wake-word service.
- File browsing, device commands, and Android permission flows.
- Production certificate provisioning and server identity pinning.

## Build locally

Install Flutter stable and Android SDK, then run:

```sh
flutter pub get
flutter analyze
flutter test
flutter create --platforms=android .
flutter build apk --debug
```

The CI workflow generates Android scaffolding during the build and publishes a debug APK artifact. A successful debug build is only a development artifact; real-device pairing and end-to-end security tests are required before calling KALI usable.

- A native file-transfer screen is connected to the PC's existing typed transfer tools. Downloads are streamed in 96 KiB chunks, written to a temporary file, and retained only after both size and SHA-256 checks pass. Uploads are limited to 25 MB, use a phone-side confirmation showing the destination, and land in the selected approved root's `KALI Inbox`; the PC verifies the hash and never overwrites an existing file.
- The transfer picker blocks executable/script/shortcut and macro-enabled file types. Transfer actions require the `files.transfer` scope; searching download candidates also requires `files.read`. The screen uses animated progress, short UI updates, and streaming I/O to avoid loading complete files into memory.
- App-wide navigation now uses iOS-style page transitions on Android and iOS, with bouncing scroll physics and restrained animated state changes. This is an initial motion-design baseline; real-device frame-rate and startup-time measurements are still pending. Unvisited tabs are mounted only when opened, avoiding device/network initialization during the initial Home screen launch.
