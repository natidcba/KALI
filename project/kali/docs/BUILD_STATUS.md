# KALI build status v0.3 (complete inventory)

Original build was tested in a Linux sandbox. Review rerun: Linux, Python 3.13, Node 22. **No Windows, no real Android phone, no Flutter/Android SDK, no Playwright/Chromium in this review runtime, no real microphone or speakers.**
No APK and no Windows `.exe` exist. Run everything with `python scripts/run_tests.py`.

## How well is it verified?
| | |
|---|---|
| Automated tests (this review rerun) | **330 passed, 5 skipped**: 54 integration/e2e/protocol passed + 1 browser E2E skipped (Playwright/Chromium unavailable) + 84 control plane + 139 PC agent (4 Windows-only DPAPI tests skipped) + 53 web client (Node). Suites were run individually because the combined runner exceeded this environment’s execution window. |
| Real-browser end-to-end | Reported as passing in the original build environment; **not reverified in this review runtime** because Playwright/Chromium is unavailable. |
| Cross-language checks | JS and Python reproduce identical signatures, canonical JSON, wake-word decisions (47 phrase cases, 8 state-machine scripts) |
| Mutation checks | ~110 deliberate breakages of security/privacy logic across all phases; each is caught by a test |
| Bugs the tests found in my own code (all fixed) | corrupt key file shadowing a good key - theme contrast 4.49:1 - "hey kali <command>" run as the command - slow commands reported failed - **saying "Hey KALI" crashed browsers** - "Bye KALI" ignored mid-speech - toggle states invisible to screen readers - **any PC result containing a float failed signature verification in the phone** - discovery replies suppressed by my own anti-amplification rule - OneDrive online-only files silently downloaded when indexed |
| **Never run** | Windows (anything), a real Android device, real mic/speech engines/TTS voices, real Spotify, real Ollama, ruff/mypy, any real network between two devices |

## FINISHED and tested
**Core**: signed-request auth (no bearer tokens), replay/skew protection, one-time pairing with proof-of-possession, owner approval + fingerprints on both screens, per-pairing scopes, revocation (instant, also on the PC), sessions, audit with secret redaction, rate limits, TLS with a name-constrained local CA (OpenSSL-verified), no plaintext off loopback.
**Master power switch**: server-enforced per phone; off ends live sessions on every PC and refuses connect/commands/chat (423) until switched on; survives reload; web UI releases the microphone.
**PC tools (19, typed, scoped, audited)**: system status, allowlisted app launch, open URL, **media.open_in_app** (Spotify/YouTube/YouTube Music search from fixed, injection-tested templates), search/preview/open files, **find_and_open**, preview -> confirm -> apply -> undo organisation (never deletes/overwrites), **file download** (chunked, SHA-256 verified) and **upload** (confirmed with name/size/destination, only into `KALI Inbox`, no executables/scripts, never overwrites, hash verified).
**One-sentence commands**: "open Blinding Lights in Spotify" (opens the search; you press play), "open my latest chemistry pdf", "open chrome", "find ...", etc., from phone *or* PC voice.
**AI**: tool planner (cannot invoke unregistered tools, ungranted scopes, or skip confirmation; plans are never executions), mock + Ollama adapters (Ollama only vs a fake server), deterministic fallback, outage handling.
**Memory & history**: per-phone, saved only on explicit request, incognito, history on/off, memory on/off, delete one/all, never audited, bounded.
**Customisation**: assistant name (wake/sleep phrases follow it), accent colour (any colour, always readable on black), voice profile (female-warm / male-deep / neutral), voice choice, speed, pitch - live, saved server-side.
**Phone app (web app, black-and-gold)**: pairing, multi-PC selection, connect/disconnect, offline-PC handling (never queued), chat, files (search/open/download/upload), activity, settings, push-to-talk and hands-free "Hey/Bye <name>" (while the app is open), installable, service worker, strict CSP, XSS-tested, results accepted only if signed by the PC key pinned at pairing, changed PC identity blocks commands.
**PC voice mode (works with NO phone)**: this PC listens for "Hey <name>" itself; off by default; owner-only switch; only 9 low-risk tools; honours tool toggles/pause; rate-limited; audited without transcripts; ignores its own speech; `Bye <name>` cuts in. Tested end-to-end with text input and as real CLI processes.
**Discovery**: opt-in UDP responder + client (name/URL/cert fingerprint only, nonce-echoed, no amplification, rate-limited). Tested over loopback unicast.
**Agent**: key protection (passphrase scrypt+AES-GCM tested; DPAPI written), legacy-key migration, portable mode (`--portable`, one folder, tested as real processes), cross-platform test runner, CI workflow.

## WRITTEN but UNVERIFIED (needs a real machine)
- **Windows DPAPI key protection** (Windows-only tests exist; only CI/your PC can run them).
- **Windows CI + PyInstaller portable `.exe`** (`.github/workflows/ci.yml`, `scripts/build_windows_agent.ps1`) - push to GitHub to get the first Windows result.
- **Windows speech**: `SapiTts` (female/male hint via PowerShell, text only on stdin), `VoskSource` (offline mic recognition), `EspeakTts` - argv/behaviour tested, audio never produced.
- **Hands-free in the web app** with a real mic/voices (tested with a fake speech engine only).
- **Remote access**: TLS/wss/pinning proven on this machine's non-loopback address only.
- Everything on `docs/ANDROID_INSTALL.md` (install steps are standard Chrome behaviour, not exercised on a phone).

## LEFT to build (nothing below exists)
| Priority | Item | Why it's not done / what it needs |
|---|---|---|
| 1 | **Native Android app (Flutter/Kotlin) + APK** | needs Flutter/Android SDK. It is the ONLY way to get: listening with the **screen off / app closed** (foreground service with microphone), an always-on wake word, automatic PC discovery on the phone, Android Keystore, push alerts. A web app cannot do these |
| 2 | **"Works when the phone is off"** | physically impossible for the phone. What exists: the **PC voice mode** (needs only the PC) and the **power switch**. Screen-off/locked phone = item 1 |
| 3 | **Windows validation** | run CI / your PC; fix what Windows reports (paths, junctions, `os.startfile`, hidden/system attributes, DPAPI) |
| 4 | **Windows tray + dashboard** (approve pairings, toggles, status without a terminal) and **autostart / installer** | no Windows/GUI toolchain here |
| 5 | **Camera recognition ("identify anything")** | no vision pipeline: needs a vision model (Ollama llava / a cloud API) + image sanitising + safety rules. Even then it gives *guesses with confidence*, never guaranteed facts; cannot "know everything" |
| 6 | **Spotify auto-play** | needs Spotify Web API OAuth (+ Premium). Today it opens the search |
| 7 | Premium voices (ElevenLabs/Piper adapters) | the "sexy" voice is currently only a pitch/pace profile on whatever voices the device has |
| 8 | End-to-end encryption of results; encryption at rest for history/memory; hardware-backed phone key | results (incl. file paths/contents in transfers) pass through the control plane in the clear; do not use a third-party relay yet |
| 9 | Swap the hand-written HTTP/WebSocket server for FastAPI/uvicorn | stack deviation from the spec; less battle-tested |
| 10 | QR scan pairing, phone WebSocket/push, multi-user, lint/type checks, accessibility audit, PC voice integrated into `kali_agent run` + autostart |  |

## Next steps (suggested order)
1. Push to GitHub -> read the Windows CI result. 2. Install the web app on your phone (`docs/ANDROID_INSTALL.md`) and report what breaks. 3. Turn on PC voice mode on your PC (`kali_agent voice enable`, add Vosk + a model) and try "Hey KALI ...". 4. Build the native Android app on a machine with Flutter/Android Studio - it unlocks screen-off listening.


## 2026-12-09 — phone-native assistant actions

- Added locally persisted assistant identity preferences: assistant name, wake phrase, and wake response.
- Added an Assistant Identity settings screen.
- Added phone-side natural-language action matching for launching Spotify/YouTube/YouTube Music and opening Google or ChatGPT search URLs. These actions do not require a paired PC.
- Routed recognized phone actions through the voice page before the remote AI chat path.
- Added tests for supported command recognition and for avoiding false classification of ordinary conversation.
- Important: this is not background wake-word listening. The wake phrase is currently a saved preference only; push-to-talk remains the active voice mode. Open-ended AI chat and advice still require the configured KALI AI service. App launch/search support depends on Android app handlers and network availability.
- Pending verification: Flutter analysis, widget/unit tests, Android APK build, and physical testing on the Galaxy A31.

- Follow-up: the configured wake phrase and greeting are now honored inside an active push-to-talk session (for example, saying "Hey KALI" produces the configured "Hey Nati" greeting). This is not an always-on/background wake listener.
- Added preference persistence tests and natural-language command recognition tests.
- CI note: GitHub Actions runs triggered during this change have been returning failures before any job steps are reported (empty step lists and no retrievable job logs). This prevents a trustworthy build/test result; investigate repository Actions availability/billing or runner setup before treating CI as green.

- Voice interaction improvement: a completed push-to-talk utterance is now submitted automatically after Android speech recognition marks it final. Typed messages still use the Send button. Recognized app/search commands are routed to phone actions without requiring a paired PC; ordinary conversation is sent to the configured AI chat service.
- The default wake phrase currently produces the configured greeting only inside a user-started push-to-talk session. No background microphone or always-on wake service has been implemented.

## 2026-12-09 — native reminders milestone

- Added a local reminder store using SharedPreferences and scheduled Android notifications.
- Added a Reminders screen to the home page with create, list, mark-complete, and delete controls.
- Added spoken/typed reminder creation for phrases such as "remind me to study physics in 30 minutes", "remind me to revise chemistry at 7:30 pm", and "remind me to attend class tomorrow at 8 am".
- Added voice queries for "what are my reminders" / "what is my schedule" and voice cancellation when the reminder title matches exactly.
- Added parser tests for relative times, clock times, tomorrow, rollover to tomorrow, and malformed requests.
- Android build workflow now injects notification permission, boot-receive permission, and the local-notification receivers so scheduled reminders can be restored after device restart.
- Scheduling uses Android's inexact-while-idle mode to avoid requesting exact-alarm access. Android may deliver a reminder a little later than its selected time; battery restrictions and notification permission can also affect delivery.
- Not yet verified on a physical Android phone. GitHub Actions runs continue to fail before exposing any job steps/logs, so the latest code has not yet been confirmed by a successful Flutter analysis, test, or APK build.


## 2026-12-09 — Voice reminder repair and expanded phone app commands

- Repaired the reminder command branch in `apps/mobile/native/lib/voice_page.dart`. The prior version contained an incomplete cancellation regular expression and referenced the schedule command branch without defining the normalized request. Cancellation now matches an exact pending reminder title, deletes a unique match, and asks the user to resolve ambiguous matches in the Reminders page.
- Expanded `apps/mobile/native/lib/phone_action_service.dart` app-launch phrases to include Spotify, YouTube Music, YouTube, WhatsApp, Telegram, Chrome, and Google Maps/Maps. These use external Android URI/deep-link handling; availability depends on the installed app and Android's handlers. This is a supported-launch list, not full installed-app discovery.
- Commits: `942d2f92aacc8d2ee6a51936ce8eb2bf99267a53` (reminder voice repair), `fd64772b1ddadf56de0aa57bddf6aefd12e90530` (expanded app launch commands).
- GitHub Actions runs for both commits ended in failure within seconds. GitHub's run/job API exposed no step list or log URL, and the log endpoint returned BlobNotFound. The cause is unknown; do not interpret this as a successful build or a confirmed source-level failure.
- No new Android APK was produced or verified. The latest successful APK artifact predates the reminder changes and must not be presented as containing these features.
- Next engineering step: restore actionable CI diagnostics, then implement a native Android app catalog with narrowly scoped package visibility and package-manager launch support. Test on a real Android device before claiming installed-app discovery works.


## 2026-12-09 — Native Android installed-app discovery milestone

- Added `apps/mobile/native/android_templates/MainActivity.kt`, a Kotlin method-channel bridge with `listLaunchableApps` and `launchApp`.
- The native catalog uses Android PackageManager launcher intent queries and revalidates a package against the launchable list before opening it.
- Updated the Android build workflow to generate the Android project with package `com.negusdigital.kali`, install the Kotlin activity template, and declare a narrow launcher-activity `<queries>` filter. No `QUERY_ALL_PACKAGES` permission is requested.
- Added Flutter app catalog service and a searchable Phone apps page. Added a home-screen entry.
- Replaced the fixed phone app command allowlist with matching against the actual launchable app list. Exact matches are preferred; a partial label match launches only when it is unique. Ambiguous requests ask the user to choose.
- Added parser tests in `test/installed_apps_service_test.dart` and feature notes in `apps/mobile/native/docs/ANDROID_APP_DISCOVERY.md`.
- Important: the Kotlin file is copied into the generated Android project during CI. It is not a directly installable Android source tree in the repository.
- Verification is pending. No claim of a successful APK or real-device test until GitHub Actions succeeds and the app is tested on an Android 12 phone.


### Follow-up verification — 2026-12-09

- GitHub Actions runs triggered by the installed-app discovery changes completed with failure: Flutter CI run `48393039855`, Android APK run `48393039831`, and cross-platform CI run `48393077925`.
- The GitHub job endpoint returned no steps for these jobs; the job-log endpoint has not provided usable logs. The runs started and completed within a few seconds, before any step was reported. The failure cause remains unknown and cannot be attributed to the new Kotlin/Dart code from the available evidence.
- No APK artifact was produced for this milestone. The native app catalog is committed source only and remains unverified until CI diagnostics are restored and the Android 12 device test is completed.


## 2026-12-09 — user-controlled local memory milestone

- Added a phone-local memory store with explicit add/list/update/delete operations, capped at 50 notes and 500 characters per note.
- Added a KALI memory screen reachable from Home, with separate phone-only and paired-server memory sections.
- Added signed mobile API methods for server memory CRUD and the server-side memory privacy setting.
- Paired-server voice commands now use the existing control-plane memory handler; the server can include those user-approved notes in normal AI replies while memory use is enabled. Incognito requests skip memory on the server.
- Unpaired/offline explicit remember commands fall back to phone-only memory. Local notes are not uploaded automatically.
- Added a switch to disable server memory use without deleting saved notes, plus add/edit/delete controls for server and local notes.
- Added separate, confirmation-protected controls to clear all phone-only memories or all memories stored for the paired phone's server; added a regression test for clearing the local collection.
- Added automated tests for local persistence, input limits, explicit command parsing, and signed memory/settings API requests.
- Privacy boundary: local SharedPreferences notes are not encrypted; do not save passwords or recovery secrets. Server memory is scoped to the paired phone and depends on the user's control-plane deployment and storage configuration.
- Verification remains pending: GitHub Actions jobs fail within seconds with empty step lists, runner ID 0, and no retrievable logs; no APK has been verified and no physical Galaxy A31 test has been performed.
- Next: restore a functioning GitHub Actions runner, then build and test the Android app before adding more background or cross-device capabilities.


## 2026-12-10 — persistent conversational continuity

- Added a phone-local conversation-session pointer so KALI can resume the active server conversation after the app is closed and reopened.
- The phone stores only the conversation ID and the paired server/phone identity; chat messages remain on the control plane and continue to follow the server's history setting.
- The pointer is cleared when the paired profile changes or when the server returns no conversation ID (for example, history disabled or incognito).
- Added tests for restoring the same conversation, profile isolation, clearing, and malformed IDs.
- Wired both normal chat and explicit remote memory chat/recall to update the saved pointer.
- Verification pending: this environment has no Flutter/Dart SDK. The GitHub Actions run for commit `54b2e8a` failed across all four matrix jobs within seconds, with no steps or logs exposed. This feature has been committed but is not yet compiled or tested on the Galaxy A31.

## 2026-12-10 — saved conversation history controls

- Confirmed the control plane already provides phone-scoped create/list/read/delete-one/delete-all conversation routes, backed by per-phone database records and message ownership checks.
- Added signed mobile API methods for creating, listing, reading (up to 500 messages), deleting one conversation, and clearing all conversations. IDs are validated before being placed in route paths.
- Added API tests for route paths, request signing, title payload, message limit query, and invalid IDs.
- Added a black-and-gold Conversation history screen to browse saved chats, read messages, continue a selected chat, delete one chat, or clear all history. Destructive actions require confirmation.
- Added a Conversation history entry point to the Voice page. Continuing a saved chat restores its server conversation ID as the active session.
- Added owner-scoped conversation renaming through a signed PATCH route, request validation, API tests, and matching OpenAPI schema.
- Added rename actions from both the conversation list and open conversation view; titles are limited to 80 characters and whitespace is normalized.
- Verification pending: GitHub Actions is still failing before job steps/logs are available. No APK or physical Android test is claimed.

## 2026-12-10 — start a fresh conversation

- Added explicit "new chat" / "start a new conversation" command recognition with tests that avoid matching ordinary discussion.
- Added a visible **New conversation** control to the Voice page.
- Starting fresh clears only the active conversation pointer on the phone; it does not delete the previous server-side conversation.
- The next normal AI message starts a new server conversation when server history is enabled.
- Verification pending: no Flutter/Dart SDK is available in this environment. GitHub Actions has been failing before exposing step logs, so these changes are committed but not yet compiled or tested on-device.
