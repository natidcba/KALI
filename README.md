# KALI

KALI is a personal assistant that connects a phone to owner-authorised computers through signed, permissioned, audited tools.

## Project source

The active project is in [`project/kali/`](project/kali/README.md).

- [Build status and remaining work](project/kali/docs/BUILD_STATUS.md)
- [Security status](project/kali/docs/SECURITY_STATUS.md)
- [Quick start](project/kali/docs/QUICKSTART.md)
- [Native Android app status](project/kali/apps/mobile/README.md)
- [Flutter native app source](project/kali/apps/mobile/native/README.md)

## Current status

The v0.3 backend, Windows agent, and phone PWA are in the source tree. The native Android app/APK is not built yet, and real-device acceptance testing is still required.

## CI

GitHub Actions runs the Python and web-client test suites on Linux and Windows, Python 3.11 and 3.12. It also attempts a portable Windows-agent build after the test matrix passes.

The original reviewed archive is retained at [`KALI_v0.3_reviewed.zip`](KALI_v0.3_reviewed.zip).
