# KALI Native Android — v0.4 foundation

**Status: UI foundation only. Not a connected client and not an installable release.**

This Flutter project establishes the black-and-gold native navigation and the first screens for Home, Devices, Activity, and Settings.

## Current scope
- Flutter app manifest and native UI shell.
- Clear preview state so users are not led to believe a PC is connected.
- A widget test for the primary navigation.

## Not implemented yet
- Pairing, QR flow, challenge signing, Ed25519 key management, Android Keystore integration.
- API client, request signing, response verification, or PC discovery.
- Microphone capture, push-to-talk, wake-word service, notifications, or background operation.
- File browsing, device commands, and permission flows.

## Required protocol port
The app must follow `../../../../packages/protocol/openapi.yaml` and reproduce all cases in `../../../../packages/protocol/examples/signing_vector.json` byte-for-byte. Reuse the existing KALI protocol; do not introduce a parallel signing format. Private keys must be non-exportable where supported, and the app must verify the actual Android/OEM key-provider capabilities before claiming hardware-backed storage.

## Build locally
Install Flutter stable and Android SDK, then run:

```sh
flutter pub get
flutter analyze
flutter test
flutter build apk --debug
```

A successful debug build is only a development artifact. Pairing and end-to-end tests on the Galaxy A31 are required before calling this usable.
