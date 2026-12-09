# KALI Product Requirements

## Product summary
KALI is a premium black-and-gold personal AI assistant spanning Android and multiple user-authorized Windows PCs.

## Primary users and devices
- Android 12+ phone; initial target includes Samsung Galaxy A31.
- Windows 10/11 PCs; initial development host is an HP Victus with Ryzen 5, RTX 2050 and 16 GB RAM.

## Must-have MVP
1. Secure pairing and revocation.
2. Multiple enrolled PCs and clear online/offline state.
3. Text chat and push-to-talk.
4. Local AI provider adapter with deterministic test mock.
5. Safe PC actions: system summary, allowlisted app launch, open URL, approved-folder file search/open.
6. File index limited to user-selected folders.
7. Organization preview, explicit confirmation, collision protection and undo; no deletion/overwrite.
8. Golden UI with visible listening/processing/speaking/offline states.
9. Audit history and per-tool permissions.

## Product constraints
KALI cannot universally control every third-party Android app. Use official intents/APIs and scoped storage; explain unsupported actions. Wake word is optional and must respect Android background microphone restrictions. Remote PC control requires explicit enrollment and encrypted authenticated transport.

## Success metrics
- First PC pairs successfully in a guided setup.
- User can enroll and switch between at least two PCs.
- Revoking a device prevents further commands.
- File search returns only approved-root results.
- All destructive or externally visible actions require confirmation.
- Core flows pass automated tests and are documented.
