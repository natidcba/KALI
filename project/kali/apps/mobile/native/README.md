# KALI Native Android — v0.4 foundation

**Status: native UI and protocol foundation. Not yet a connected client or installable release.**

This Flutter project establishes the black-and-gold native navigation and the first screens for Home, Devices, Activity, and Settings.

## Implemented

- Signed REST API transport (`lib/protocol/api_client.dart`) matching the backend's `KALI1` request-signing format. The exact JSON bytes transmitted are the bytes hashed and signed; requests use timestamp, fresh nonce, device ID, and Ed25519 signature headers.
- Public pairing-code redemption with Ed25519 proof-of-possession. The API response remains pending until the PC owner approves and the phone confirms; the client does not bypass that approval step.
- HTTPS is enforced for non-loopback server addresses; plaintext is permitted only for local development.

 source
- Flutter app manifest and native UI shell.
- Clear preview state so users are not led to believe a PC is connected.
- Widget tests for the primary navigation.
- Canonical JSON encoder matching the existing KALI web signer.
- Pairing proof, envelope, request-signing, base64url, SHA-256, and public-key fingerprint helpers.
- Ed25519 signing and verification using the vetted Dart `cryptography` package.
- Device seed persistence through `flutter_secure_storage` with Android encrypted preferences.

## Security limitations — important
- The Ed25519 seed is encrypted at rest by the secure-storage plugin, but it is present in app memory when signing. This is **not** a non-exportable Ed25519 Android Keystore key and is not claimed to be hardware-backed.
- Android/OEM key-provider capabilities have not been tested on the Galaxy A31.
- The signer and storage are protocol foundations; they are not yet wired into a complete pairing UI or API client.
- No connected PC, QR pairing, owner approval, command execution, or revocation flow is available in the native app yet.

## Not implemented yet
- API client, signed HTTP requests in the app, response verification integration, or PC discovery.
- Pairing UI, QR flow, owner approval, session lifecycle, and device revocation.
- Microphone capture, push-to-talk, wake-word service, notifications, or background operation.
- File browsing, device commands, and Android permission flows.
- Android platform project scaffolding, APK build, and real-device end-to-end tests.

## Required protocol compatibility
The app follows `../../../../packages/protocol/openapi.yaml` and the examples in `../../../../packages/protocol/examples/signing_vector.json`. Tests are being added to reproduce the signing examples byte-for-byte. Reuse the existing KALI protocol; do not introduce a parallel signing format.

## Build locally
Install Flutter stable and Android SDK, then run:

```sh
flutter pub get
flutter analyze
flutter test
flutter build apk --debug
```

The current repository does not yet include the generated Android platform directory, so the APK command will not work until Android scaffolding is added. A successful debug build is only a development artifact. Pairing and end-to-end tests on the Galaxy A31 are required before calling this usable.
