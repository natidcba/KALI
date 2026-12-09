# KALI Native Android — v0.4 foundation

**Status: native pairing flow and signed API transport are implemented. The Android app is not yet built or device-tested.**

## Implemented

- Black-and-gold Flutter navigation and native pairing screen.
- Server-origin and one-time pairing-code inputs.
- Ed25519 proof-of-possession during public pairing-code redemption.
- Pairing status lookup using the pending phone device identity.
- Phone-side confirmation only after the PC owner has approved the request.
- Explicitly empty requested permission scopes in this first pairing stage. Pairing does not grant file or command access.
- Signed REST transport matching KALI1: canonical JSON, timestamp, fresh nonce, device ID, and Ed25519 signature.
- HTTPS required for non-loopback server addresses; plaintext is permitted only for local development.
- Ed25519 device seed persisted through `flutter_secure_storage`.

## Security limitations

- The Ed25519 seed is encrypted at rest by the secure-storage plugin, but it is present in app memory while signing. This is **not** a non-exportable hardware-backed Ed25519 Android Keystore key.
- Pairing UI currently asks for a server origin and one-time code. The server address is not persisted.
- The phone starts with no requested PC permissions. Permission selection and owner-granted scope display must be implemented before enabling file browsing or commands.
- Connected-PC listing, session lifecycle UI, and revocation UI are not yet integrated.
- No response-signature verification layer is currently integrated.
- No automatic polling; the user refreshes pairing status manually.

## Not implemented yet

- Android platform project scaffolding, APK build, and Galaxy A31 end-to-end tests.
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

The Android platform directory is not yet generated in this repository. The APK command must wait until platform scaffolding is committed. A successful debug build is only a development artifact; real-device pairing and end-to-end security tests are required before calling KALI usable.
