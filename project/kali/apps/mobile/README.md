# Native (Flutter) app - NOT BUILT

The phone client that exists today is the web app in `apps/web` (see docs/ANDROID_INSTALL.md). The Flutter app was not built: no Flutter/Dart/Android
toolchain in the build environment, so code could not be compiled, analysed or run.

A native app would add what a browser cannot do: automatic PC discovery (UDP/mDNS), an always-on wake word, background operation, Android Keystore.

## Ready for it
* `packages/protocol/openapi.yaml` (generated from the real routes, drift-tested) and `examples/signing_vector.json` (Dart is correct only if it reproduces every signature and canonical-JSON case byte-for-byte).
* `apps/web/public/js/{crypto,api,voice,theme,format}.js` - a complete, tested reference implementation of signing, pairing, result verification, wake-word logic and theming to port.
* Protocol contract: Ed25519 non-exportable key; every request signed; commands signed by the phone; results verified against the PC key pinned at pairing; fingerprints compared on both screens; AI output is proposals only.
