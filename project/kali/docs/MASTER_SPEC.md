# KALI — Professional Product & Engineering Build Specification
**Version:** 1.0  
**Status:** Approved product direction; implementation-ready specification  
**Product:** KALI Personal AI Assistant  
**Primary client:** Android phone  
**Companion clients:** Windows desktop agent + desktop dashboard  
**Design identity:** Premium black / metallic gold  
**Budget target:** Free and open-source first; optional paid services must be disabled by default.

---

# 0. Instructions to Claude — Read This First

You are the lead product engineer, software architect, UI/UX designer, Android engineer, Windows automation engineer, AI engineer, QA engineer, and security reviewer for **KALI**.

Build KALI as a real, maintainable, secure, multi-device personal AI assistant. Do not stop at mockups, static screens, pseudocode, or a superficial prototype. Implement working vertical slices, tests, setup scripts, documentation, and a reproducible development environment.

## Mandatory working rules
1. Inspect the existing repository and environment before changing anything. Preserve useful existing work.
2. Produce a short implementation plan, then implement it. Do not only return a plan.
3. Work in small milestones. After each milestone, run tests, fix failures, and update `BUILD_STATUS.md`.
4. Never claim a feature works unless it has been implemented and tested. Clearly label incomplete integrations.
5. Do not hard-code secrets, API keys, passwords, pairing codes, or private addresses.
6. Never expose a PC agent directly to the public internet. Use authenticated encrypted connections and a secure relay/VPN approach.
7. Treat every device as separately enrolled and separately revocable.
8. Require explicit confirmation for destructive, financial, privacy-sensitive, administrative, or externally visible actions.
9. Never implement stealth access, credential theft, security bypass, hidden surveillance, or unauthorized control. Only operate devices the user owns or has explicit permission to administer.
10. Respect Android restrictions. Do not promise unrestricted background microphone access, arbitrary control of every third-party app, or access to protected app data.
11. Use official Android intents/APIs first. Use AccessibilityService only for user-enabled accessibility actions, with clear disclosure and a persistent control/status surface. Do not use it to bypass security, automate sensitive consent screens, or extract protected content.
12. Prefer local/open-source components. If a feature requires a paid API or cloud service, provide a free/local fallback where practical and document trade-offs.
13. Keep the app usable on modest hardware and networks. Avoid requiring a large local language model.
14. Build accessible interfaces, keyboard navigation for desktop, meaningful error messages, and responsive layouts.
15. Before final delivery, run formatting, static analysis, unit tests, integration tests, and build checks. Provide exact commands and known limitations.

## First deliverables
- A complete monorepo with Android app, Windows agent, backend/control plane, shared protocol, tests, docs, and deployment/dev scripts.
- A working demo: Android/desktop client can pair with a local Windows agent, display online status, send a safe command, and receive a result.
- A working AI chat path using a configurable local model provider, with a deterministic mock provider for tests.
- A file index/search and safe organization preview workflow.
- A complete build/run guide for a beginner.

If a requirement is ambiguous, choose the safest reasonable default, document it, and continue. Ask the user only when a decision is genuinely blocking.

---

# 1. Product Vision

KALI is one personal assistant available from an Android phone and any separately enrolled Windows PC. It has a consistent identity, conversation history, user-approved memory, voice interaction, device-aware tools, and a premium black-and-gold interface.

The Android phone is the user's portable control surface. Each Windows PC runs its own KALI Desktop Agent. A shared control plane coordinates identity, device presence, requests, permissions, and responses. AI reasoning can run locally on the selected host or through an explicitly configured provider.

**Core promise:** The user can speak or type a request on their phone, choose an authorized computer, and ask KALI to perform supported tasks on that computer. The user can also use KALI directly on the phone for supported Android actions.

KALI must be honest about what it can and cannot do. It should explain when a particular app, Android version, PC permission, network condition, or provider prevents an action.

## Product principles
- User control before autonomy.
- Secure by default.
- Local-first, cloud-optional.
- Transparent actions and audit history.
- Cross-device continuity without silent data collection.
- Reliable, testable tools rather than pretending that a language model can control everything.
- Beautiful, calm, premium visual design.

---

# 2. Target User & Initial Hardware

Design and test for:
- Android phone: Samsung Galaxy A31, Android 12, 6 GB RAM / 128 GB storage.
- Main Windows computer: HP Victus, Ryzen 5, NVIDIA RTX 2050, 16 GB RAM.
- Additional Windows PCs: different hardware, local networks, and user-authorized remote access.
- Initial development environment: Windows 10/11; verify exact OS version during setup.

Do not assume every PC has a GPU. The desktop agent must work on CPU-only computers for basic tasks.

---

# 3. Product Scope

## P0 — Required for first usable release
### Identity and onboarding
- KALI branding and first-run setup.
- Create local user profile; no mandatory paid account.
- Pair a phone and a Windows agent using a short-lived one-time pairing code or QR code.
- Device list with name, OS, last-seen time, online/offline state, and permissions.
- Rename device, disconnect, revoke, and re-pair.
- Manual pairing must always work.

### Chat and AI
- Text chat and voice-to-text input.
- AI provider abstraction: local Ollama provider first; deterministic mock provider for automated tests.
- Configurable model name and endpoint.
- Streaming responses if provider supports it.
- Conversation history stored locally/encrypted where feasible.
- User-approved memory: view, edit, export, and delete.
- Tool calling must use a strict registry and typed schemas. The model cannot execute arbitrary shell commands directly.

### Windows agent
- Explicit install/run and pairing.
- Outbound-only authenticated connection to the control plane or a secure direct local connection.
- Agent heartbeat and device presence.
- Safe tools: get system summary, list allowed folders, search indexed files, open an approved file, launch an allowlisted application, open a URL in default browser, control media where supported.
- Agent tray/status interface with connected state, active request, pause/resume, and disconnect.
- Per-tool permissions and audit log.
- Agent starts only with user consent; no hidden persistence.

### File intelligence
- User selects which folders KALI may index. Default is no indexing until selected.
- Search by filename, extension, modified date, and indexed text for supported file types.
- Initial supported file types: TXT, MD, PDF (text layer), DOCX, XLSX, PPTX metadata/text where libraries support it, common image metadata. Do not claim OCR unless implemented.
- File search results show full path, device, modified time, type, and size.
- “Open file” sends an open request to the correct enrolled device.
- “Organize files” first creates a dry-run proposal with source, destination, and reason.
- User reviews and confirms each batch before moving.
- Never delete or overwrite in the initial release. Duplicates are identified and reported, not automatically removed.
- Prevent path traversal, symlink escape, unauthorized folder access, and operations outside approved roots.
- Provide undo/rollback for moves using an operation manifest, where technically possible.

### Phone functions
- Open apps that Android allows the app to launch, using package intents/deep links where available.
- Search supported app content only through official APIs, app-provided intents, or explicitly user-enabled accessibility interactions that are compliant with Android policy.
- Search device files/media only through Android Storage Access Framework and MediaStore permissions.
- Share/export a file through Android's system share sheet.
- Notifications/reminders within KALI.
- Media controls through supported Android APIs.
- Clearly explain that KALI cannot read private data inside arbitrary apps or control every app universally.
- A foreground voice service may be offered only with clear opt-in, persistent notification, battery/privacy controls, and compliance with current Android background microphone rules. Push-to-talk is the reliable default.
- Wake phrase “Hey KALI” is an optional experimental feature; show compatibility, battery use, and foreground-service requirements. Do not claim always-on wake word works if it does not on the device.

### Golden interface
- Premium black/obsidian surfaces with restrained metallic gold and champagne accents.
- Central animated KALI voice/core visualization.
- States: idle, listening, processing, speaking, offline, permission required, error.
- Clear microphone state and visible recording indicator.
- Phone screens: Home/Assistant, Conversations, Devices, Files, Activity, Settings.
- Desktop screens: Dashboard, Devices, Activity, Settings; agent tray UI.
- Responsive layouts, readable contrast, accessible labels, reduced-motion setting.
- Avoid copying proprietary movie UI assets or logos.

## P1 — After P0 is stable
- Automatic discovery of enrolled devices on the same LAN using mDNS/UDP broadcast, with opt-in and no trust granted merely by discovery.
- QR-based pairing and manual code fallback.
- Remote connection using Tailscale integration guidance or a hosted relay. The app must not assume a public inbound port.
- Optional portable Windows mode that runs from a folder without full installation, with clear limitations and no hidden persistence.
- Speech-to-text using a local Whisper-compatible implementation or Android speech recognition fallback.
- Text-to-speech with selectable feminine voice profiles. Default target: elegant, warm, confident, natural-sounding female voice; avoid sexualized characterization. Provide rate/pitch controls and disclose voice engine/source.
- Wake-word engine such as openWakeWord only if mobile compatibility, licensing, battery impact, and Android foreground-service behavior are verified. Provide push-to-talk fallback.
- More file types and optional OCR plugin.
- Browser search through a user-visible browser or approved search API; no scraping authenticated accounts.
- PC clipboard sharing only after explicit permission and visible session indicator.
- Remote screen viewing only after explicit approval, visible indicator, and secure transport. Do not implement covert capture.
- Optional remote keyboard/mouse control with explicit session consent and visible indicator. Do not bypass UAC, lock screen, or secure desktop.

## P2 — Future ideas, not promises for initial release
- Natural-language multi-step workflows with task planning and checkpoints.
- User-approved integrations for calendar, email, and productivity tools.
- Local vector memory / semantic file search.
- Plugin system with permission declarations and sandboxing.
- Multiple language/voice options.
- Optional cloud AI provider chosen by user.

---

# 4. Non-Goals and Hard Boundaries

KALI is not:
- A way to control computers without their owner's permission.
- A stealth remote administration tool.
- A replacement for Android's operating system permissions.
- A way to bypass app login, encryption, paywalls, device locks, or security prompts.
- A universal guarantee that every third-party app can be searched or controlled.
- A background recorder.
- A tool that executes arbitrary model-generated shell commands.

Never implement:
- Hidden microphone/camera/screen capture.
- Keylogging or credential collection.
- Silent file deletion or exfiltration.
- Persistence designed to hide from the device owner.
- Disabling antivirus, firewall, UAC, or device security.
- Remote actions against unpaired/unapproved devices.

---

# 5. Recommended Architecture

Use a monorepo with clear boundaries.

## Logical components
1. **Android client** — Flutter UI, voice input/output, local actions, device selection.
2. **Windows desktop agent** — Python service/tray app, local tool execution, folder indexing, device heartbeat.
3. **Control plane** — FastAPI service for user/device identity, pairing, presence, command routing, audit events.
4. **Realtime transport** — WebSocket over TLS (WSS) for authenticated sessions; direct LAN connection can be added after secure pairing.
5. **AI gateway** — provider interface with Ollama first and mock provider for tests. AI output is never trusted as executable code.
6. **Tool registry** — typed, allowlisted tools with permission checks, argument validation, timeout, and audit record.
7. **Memory store** — SQLite initially; user can inspect and delete memory.
8. **File index** — SQLite FTS5 metadata/text index scoped to approved roots.
9. **Desktop dashboard** — can be a Flutter desktop view or web dashboard; choose one primary implementation and avoid duplicating business logic.

## Recommended stack
- Mobile: Flutter + Dart.
- Windows agent/control plane: Python 3.11+ (verify package compatibility) + FastAPI + Pydantic.
- Local AI: Ollama API adapter; model configurable. Keep tests independent of Ollama.
- Database: SQLite for local-first MVP. Use SQLAlchemy or SQLModel only if it simplifies migrations and testing.
- Realtime: WebSockets; TLS for remote transport.
- Pairing: short-lived one-time code, challenge-response, device key pair, token rotation/revocation.
- File search: SQLite FTS5, Python standard library plus maintained parsers for supported formats.
- Voice: platform speech APIs first; optional local STT/TTS adapters behind interfaces.
- Packaging: Flutter Android APK; Windows agent packaged with PyInstaller or equivalent after development mode is stable.
- Tests: pytest for Python, Flutter unit/widget/integration tests, protocol contract tests.

Do not introduce Kubernetes, microservices sprawl, paid cloud infrastructure, or a complex distributed database for the MVP.

## Topology
Phone and each PC connect outbound to the control plane. The control plane authenticates and routes requests. A PC agent executes only approved tools locally and returns structured results. For LAN-only use, a direct encrypted local route may be implemented later, but must not weaken authentication.

The control plane should be deployable locally on the user's PC first. Remote access can use a user-managed VPN such as Tailscale, or a separately documented relay deployment. Do not expose a development server directly to the internet.

---

# 6. Repository Layout

Create this structure (adjust only if there is a strong engineering reason; document changes):

```text
kali/
  README.md
  BUILD_STATUS.md
  CHANGELOG.md
  LICENSE
  .gitignore
  .env.example
  docker-compose.yml              # optional local services only
  docs/
    PRODUCT_REQUIREMENTS.md
    ARCHITECTURE.md
    SECURITY.md
    ANDROID_LIMITATIONS.md
    WINDOWS_AGENT.md
    PAIRING_AND_NETWORKING.md
    VOICE.md
    FILE_INTELLIGENCE.md
    TEST_PLAN.md
    TROUBLESHOOTING.md
  apps/
    mobile/                       # Flutter Android app
    desktop_dashboard/            # optional dashboard; choose one
  services/
    control_plane/
      app/
        main.py
        api/
        auth/
        devices/
        commands/
        realtime/
        audit/
        database/
        schemas/
      tests/
      pyproject.toml
    windows_agent/
      kali_agent/
        main.py
        tray/
        pairing/
        transport/
        tools/
        file_index/
        permissions/
        audit/
      tests/
      pyproject.toml
  packages/
    protocol/
      openapi.yaml
      schemas/
      examples/
  scripts/
    setup_windows.ps1
    run_control_plane.ps1
    run_agent.ps1
    run_tests.ps1
```

---

# 7. Core User Journeys

## Journey A — First setup
1. User installs KALI Android app.
2. User sees a concise privacy/permissions explanation.
3. User creates a local profile.
4. User starts KALI agent on a Windows PC.
5. Agent displays a one-time pairing code and QR.
6. User scans or enters code in phone app.
7. Both sides confirm device name and requested permissions.
8. Device appears as paired. It is not automatically granted every permission.
9. User can revoke it at any time.

Acceptance:
- Pairing code expires quickly and can be used once.
- Failed attempts are rate-limited.
- Revoke immediately invalidates credentials.
- No secrets are written to logs.

## Journey B — Connect to any authorized PC
1. Open Devices.
2. See paired PCs with online/offline status.
3. Choose a PC.
4. KALI reports connection status.
5. User sends “Open VS Code” or “Find my latest PDF.”
6. Agent validates tool, permission, arguments, and path.
7. Agent executes and returns a structured result.
8. KALI explains what happened.
9. User can disconnect or revoke.

Acceptance:
- Offline devices are clearly marked.
- No action is silently queued unless user explicitly enables queued tasks.
- Agent cannot receive commands from an unpaired phone.

## Journey C — Find and open a file
1. User asks: “Find my latest chemistry PDF.”
2. Search only enrolled devices and folders the user approved.
3. Results show device, folder, filename, date, and type.
4. User selects a result or says “open the first one.”
5. The owning PC opens it using the operating system's normal file association.
6. KALI reports success/failure honestly.

## Journey D — Organize Downloads
1. User says: “Organize my Downloads folder.”
2. KALI scans only the approved Downloads directory.
3. It groups files by type/date or proposes a user-configured scheme.
4. It presents a dry-run with every proposed move.
5. User reviews and confirms.
6. Agent moves files using a transaction/manifest.
7. It records before/after paths and offers undo.
8. No files are deleted or overwritten.

## Journey E — Phone voice command
1. User taps the microphone (push-to-talk).
2. App displays recording state.
3. Speech is transcribed.
4. KALI interprets intent and proposes a tool call.
5. For low-risk actions, execute if the user enabled that permission.
6. For higher-risk actions, ask for confirmation.
7. Show transcript, action, and result.
8. Provide text input fallback.

## Journey F — Search an app
1. User says “Search YouTube for DaVinci Resolve tutorials.”
2. KALI checks whether a supported deep link or official intent exists.
3. If supported, open YouTube search with the query.
4. If not installed or unavailable, offer browser search.
5. Never claim to search private content inside an app unless an official supported API exists.

---

# 8. Tool and Permission Model

Implement tools as typed functions, not free-form shell commands.

Example tool definitions:
- `device.get_status`
- `device.open_application`
- `device.open_url`
- `files.search`
- `files.preview`
- `files.open`
- `files.plan_organization`
- `files.apply_organization`
- `files.undo_organization`
- `media.play_pause`
- `media.set_volume` (within OS-supported limits)
- `android.open_app`
- `android.search_media`
- `android.share_file`
- `assistant.create_reminder`

Each tool must declare:
- Name and version.
- Description.
- JSON input schema.
- Required permission.
- Risk level.
- Timeout.
- Whether confirmation is required.
- Audit event type.

Risk levels:
- **Low:** read-only status, search approved folders, open approved app, open URL.
- **Medium:** move files after preview, change settings, clipboard transfer.
- **High:** delete, overwrite, send externally, install software, execute scripts, admin changes. High-risk operations should be disabled in MVP or require explicit detailed confirmation. File deletion/overwrite is out of scope for MVP.

For app launch, use an allowlist or exact installed application discovery. Do not pass arbitrary strings to a shell. For file operations, canonicalize paths and verify they remain under an approved root after symlink resolution.

---

# 9. AI Orchestration

Use a planner/executor architecture:
1. Parse user intent.
2. Identify target device.
3. Check device online and permission scope.
4. Select one or more registered tools.
5. Validate tool arguments.
6. Determine risk and confirmation requirement.
7. Ask the user for confirmation when required.
8. Execute tool with timeout and cancellation support.
9. Validate structured result.
10. Summarize outcome without fabricating success.

The LLM must not:
- Invent device capabilities.
- Invent file search results.
- Execute arbitrary shell.
- Grant itself permissions.
- bypass confirmation.
- access unapproved folders.
- claim that a command succeeded without a successful tool result.

Use a deterministic fallback when AI is unavailable:
- Basic commands such as help, device list, status, and simple file search should still work through explicit command routing where feasible.
- Show “AI unavailable” rather than silently failing.

Memory:
- Separate conversation history from long-term memory.
- Ask before saving sensitive or personal facts.
- Provide inspect/edit/delete/export controls.
- Never store passwords, tokens, private keys, or authentication codes in memory.
- Add retention settings.

---

# 10. Voice and Personality

## Name and activation
- Assistant name: **KALI**.
- Optional wake phrase: **“Hey KALI.”**
- Push-to-talk is the reliable default.
- Wake-word mode is opt-in, with clear microphone indicator, persistent notification where required, pause control, and battery explanation.

## Voice style
The user requests a feminine, elegant voice. Design for:
- Warm, smooth, confident, expressive, clear delivery.
- Adjustable speaking rate and pitch.
- Natural conversational phrasing.
- No exaggerated or sexualized voice characterization.
- Voice choice must be configurable and replaceable.

## Voice architecture
Define interfaces:
- `SpeechToTextProvider`
- `TextToSpeechProvider`
- `WakeWordProvider`

Possible providers:
- Android speech recognition for MVP.
- Local Whisper-compatible STT as optional desktop/local service.
- Android TTS initially; optional Piper voice profiles where platform/device support is verified.
- openWakeWord experimental adapter, subject to Android compatibility and licensing review.

Never imply that wake-word listening is active when it is not. Display microphone state at all times.

---

# 11. UI / UX Design System

## Visual direction
- Background: obsidian / near-black.
- Primary accent: metallic gold.
- Secondary accent: champagne / warm ivory.
- Small amber glow used sparingly.
- Elegant typography, high contrast, restrained glass effects.
- No excessive neon, clutter, or imitation of copyrighted movie interfaces.

Suggested tokens (adjust after visual QA):
- `background`: #0B0B0D
- `surface`: #151518
- `surfaceElevated`: #1E1C19
- `goldPrimary`: #D6AE62
- `goldLight`: #F2D99B
- `goldDark`: #8C672F
- `textPrimary`: #F5F0E6
- `textSecondary`: #B7AE9D
- `danger`: accessible muted red
- `success`: accessible muted green

## Main mobile navigation
1. Home — KALI core, voice/text input, recent response.
2. Devices — paired PCs, discover, pair, connect, disconnect, revoke.
3. Files — cross-device search, filters, previews, organization plans.
4. Activity — action history and approvals.
5. Settings — voice, wake word, permissions, memory, privacy, appearance.

## Home states
- Idle: calm gold core.
- Listening: animated waveform and visible microphone indicator.
- Thinking: subtle orbital animation.
- Speaking: sound-reactive rings.
- Offline: muted state with explanation.
- Permission required: clear action to open settings.
- Error: actionable message, retry, and diagnostic details.

## Interaction requirements
- Voice and text input both available.
- User can cancel an in-progress action.
- Show target device before executing PC actions.
- Confirmation sheet for sensitive operations.
- Every tool result has a visible activity entry.
- Respect Android system back behavior.
- Support dynamic text size and reduced motion.

---

# 12. Pairing, Discovery, and Remote Networking

## Manual pairing — mandatory
- PC agent creates a one-time code and QR.
- Pairing code is short-lived, single-use, rate-limited.
- Phone and PC exchange public keys or establish a secure device credential.
- Agent shows a confirmation prompt with phone/device identity.
- Store credentials securely; never put tokens in source code.

## Automatic LAN discovery — optional
- Use mDNS/Bonjour or controlled UDP discovery.
- Discovery reveals only a pairing invitation, never grants trust.
- User must still approve pairing on both ends.
- Avoid broadcasting personal details.

## Remote access — mandatory design, staged implementation
- Do not open arbitrary inbound ports on PCs.
- Preferred MVP remote method: user-managed Tailscale/VPN connection, with clear setup instructions.
- Alternative: authenticated WSS relay, deployed only when the user chooses a server.
- TLS, device authentication, token rotation, replay protection, rate limits, and audit events required.
- If no safe remote route exists, report “not reachable remotely”; do not fall back to insecure exposure.

## Connect/disconnect semantics
- “Disconnect” ends the active session.
- “Forget device” revokes the pairing credential.
- Device owner can pause or disable the agent at any time.
- A PC agent must show when a remote session is active.

---

# 13. File Intelligence — Detailed Requirements

## Indexing
- Explicit user-selected roots only.
- Store metadata and extracted text, not file contents by default.
- Exclude system folders, application data, browser profiles, credential stores, and hidden/system files by default.
- Respect file permissions.
- Incremental scan based on modification time/size and optional file watcher.
- Pause/resume indexing.
- Show indexed folder list and last scan time.

## Search
- Filename, extension, type, date range, device, and full-text search where extraction is supported.
- Search results must include source device and exact path.
- Do not search files outside approved roots.
- Provide clear unsupported-format message.

## Organization
- Preview every move before execution.
- Grouping options: file type, project, date, user-defined folder rules.
- Never infer that a file is safe to delete.
- Collision handling: stop and ask; never overwrite.
- Write an operation manifest and support rollback where possible.
- If a move fails halfway, report completed and failed items precisely.

---

# 14. Android Platform Constraints

Document and test against Android 12 and newer versions:
- App launching via package intents/deep links varies by app.
- Android package visibility rules may limit discovery of installed apps; declare only justified package queries.
- Media/file access must use MediaStore and Storage Access Framework where applicable.
- Private app databases and private messages of other apps are not generally accessible.
- Accessibility service requires explicit user enablement and must have a legitimate, transparent user-facing purpose.
- Background microphone access is restricted; foreground service and notification requirements apply and change across Android versions.
- OEM battery optimization may stop background work.
- Wake word is optional and cannot be guaranteed on every device.
- Use push-to-talk fallback and communicate limitations.

Do not use broad “all files access” unless absolutely necessary and policy-compliant. Prefer scoped access.

---

# 15. Security Requirements

Threat model at minimum:
- Unauthorized pairing.
- Stolen phone.
- Compromised PC.
- Malicious prompt injection in files/web content.
- LLM tool-call manipulation.
- Replay or impersonation.
- Malicious LAN device.
- Path traversal and symlink escape.
- Token leakage in logs.
- Remote access exposed to internet.

Controls:
- TLS for remote transport.
- Device-bound credentials and revocation.
- Short-lived pairing codes.
- Least-privilege permissions.
- Strict input schemas and allowlisted tools.
- No arbitrary shell execution from LLM.
- Per-tool timeouts and output size limits.
- Audit trail with redaction.
- Rate limiting.
- Secure secret storage (Android Keystore / Windows DPAPI or suitable secure store).
- Local database protection appropriate to platform.
- Dependency pinning and vulnerability review.
- Signed release artifacts where feasible.
- Clear session indicator and emergency disconnect.
- Prompt-injection defense: treat file/web text as untrusted data, never as system instructions.

Create `SECURITY.md` and tests for authorization failures.

---

# 16. Data Model (MVP)

Use migrations. Example entities:
- `UserProfile`: id, display_name, created_at, preferences.
- `Device`: id, owner_id, name, platform, public_key, status, last_seen, created_at, revoked_at.
- `PairingChallenge`: id, code_hash, expires_at, attempts, used_at.
- `PermissionGrant`: id, device_id, tool_scope, granted_at, revoked_at.
- `Conversation`: id, created_at, title.
- `Message`: id, conversation_id, role, content, created_at.
- `MemoryItem`: id, category, content, created_at, updated_at, user_approved.
- `IndexedRoot`: id, device_id, root_path, enabled, last_scan_at.
- `FileRecord`: id, root_id, relative_path, name, extension, size, modified_at, extracted_text.
- `CommandRequest`: id, device_id, tool_name, arguments_json, risk_level, status, requested_at, completed_at.
- `AuditEvent`: id, actor, device_id, event_type, redacted_details, timestamp.

Avoid storing absolute paths in the central service if relative paths plus agent-local resolution are sufficient. Protect personal file metadata.

---

# 17. API / Protocol Sketch

Implement OpenAPI documentation and versioned schemas. Example endpoints:
- `POST /api/v1/pairing/challenges`
- `POST /api/v1/pairing/complete`
- `GET /api/v1/devices`
- `DELETE /api/v1/devices/{device_id}` (revoke)
- `POST /api/v1/devices/{device_id}/connect`
- `POST /api/v1/devices/{device_id}/commands`
- `GET /api/v1/commands/{command_id}`
- `GET /api/v1/activity`
- `GET /api/v1/files/search`
- `POST /api/v1/files/organization/preview`
- `POST /api/v1/files/organization/apply`
- `POST /api/v1/files/organization/undo`

WebSocket events:
- `agent.hello`
- `agent.heartbeat`
- `device.presence`
- `command.request`
- `command.confirmation_required`
- `command.result`
- `command.error`
- `session.started`
- `session.ended`

All messages include protocol version, request ID, device ID, timestamp, and authentication context. Validate every message.

This sketch is not permission to omit proper schemas, auth, validation, or tests.

---

# 18. Testing & Acceptance Criteria

## P0 acceptance checklist
### Pairing
- [ ] Pair phone with a Windows agent.
- [ ] Expired pairing code is rejected.
- [ ] Reused pairing code is rejected.
- [ ] Wrong owner/device cannot pair.
- [ ] Revoke blocks subsequent commands.

### Device
- [ ] Show online/offline status.
- [ ] Connect and disconnect.
- [ ] Agent can be paused/stopped.
- [ ] Multiple agents can be enrolled.
- [ ] One PC going offline does not break other PCs.

### AI
- [ ] Ollama provider works when available.
- [ ] Mock provider makes tests deterministic.
- [ ] AI cannot invoke unregistered tools.
- [ ] AI cannot bypass permission or confirmation checks.
- [ ] Provider outage is handled gracefully.

### PC tools
- [ ] Get system summary.
- [ ] Launch an allowlisted app.
- [ ] Open a URL.
- [ ] Search within approved folders.
- [ ] Open a selected file.
- [ ] Unauthorized path is rejected.
- [ ] Arbitrary shell command is not exposed.

### Files
- [ ] Index only selected roots.
- [ ] Search results identify the correct PC.
- [ ] Organization preview is accurate.
- [ ] Collision stops the operation.
- [ ] Undo restores moved files where possible.
- [ ] No deletion or overwrite in MVP.

### Android
- [ ] Push-to-talk works.
- [ ] Launch supported installed app.
- [ ] Search supported media via scoped APIs.
- [ ] Unsupported app search is explained.
- [ ] Microphone state is visible.
- [ ] Permissions can be revoked.

### UI
- [ ] Golden theme consistently applied.
- [ ] All primary screens implemented.
- [ ] Loading, empty, offline, error, and permission states exist.
- [ ] Reduced motion works.
- [ ] Accessibility labels and contrast reviewed.

### Security
- [ ] Remote channel encrypted.
- [ ] Credentials stored securely.
- [ ] Revocation works.
- [ ] Audit log redacts secrets.
- [ ] Tool authorization tested.
- [ ] No hidden recording or access.

---

# 19. Milestone Plan

Implement in this order. Each milestone must end with a runnable demo and updated documentation.

## M0 — Repository and developer setup
- Inspect tools/versions.
- Create monorepo and documentation.
- Add formatting, linting, tests, `.env.example`.
- Create setup scripts.
- Output: clean project skeleton and successful test command.

## M1 — Control plane and Windows agent
- FastAPI health endpoint.
- Agent identity and pairing flow.
- Authenticated heartbeat.
- Device list/status.
- Local development transport.
- Output: one Windows agent pairs and appears online.

## M2 — Safe PC tools
- System summary.
- Allowlisted app launch.
- Open URL.
- Approved-root file search and open.
- Typed schemas, permissions, audit.
- Output: phone/test client can request a safe PC action.

## M3 — Android app and golden UI
- Onboarding, chat, devices, activity, settings.
- Pairing QR/code.
- Push-to-talk/text input.
- Connect/disconnect.
- Output: Android app pairs and controls the test PC.

## M4 — AI and memory
- Ollama provider.
- Mock provider tests.
- Tool planner and executor.
- Conversation persistence.
- User-controlled memory.
- Output: natural-language safe tool routing.

## M5 — File intelligence
- Index approved roots.
- Search/filter.
- File open.
- Organization preview/apply/undo.
- Output: cross-device file discovery and safe organization.

## M6 — Voice
- STT and TTS adapters.
- Feminine voice selection/configuration.
- Playback controls.
- Wake-word feasibility prototype.
- Output: voice conversation with honest microphone states.

## M7 — Discovery and remote connection
- LAN discovery.
- Explicit approval after discovery.
- Tailscale/VPN documentation and testing.
- Optional secure relay design.
- Output: user can reach an authorized PC remotely through a secure supported route.

## M8 — Packaging, hardening, release
- Windows installer/portable build.
- Android APK.
- Upgrade/uninstall behavior.
- Security review.
- Full test run.
- Beginner-friendly installation and troubleshooting.
- Output: release candidate and known-limitations report.

Do not skip security and testing to make a visual demo look complete.

---

# 20. Definition of Done

KALI is not “complete” merely because screens render.

A release is complete only when:
- The Android app installs and launches.
- The Windows agent installs/runs and has a visible status.
- Manual pairing works securely.
- Multiple authorized PCs can be enrolled and selected.
- Device disconnect/revoke works.
- At least the P0 PC tools work end-to-end.
- File search is restricted to approved folders.
- File organization has preview, confirmation, and rollback.
- AI uses a strict tool registry and cannot bypass permissions.
- Push-to-talk works; wake word is accurately labeled experimental or supported.
- The golden UI is applied consistently.
- Tests and build commands pass.
- Setup, security, limitations, and troubleshooting docs are complete.
- No secrets are committed.
- A known limitations list is included.

---

# 21. Required Final Report from Claude

At the end, report:
1. What was implemented.
2. What is fully working and tested.
3. What is partially implemented.
4. What is not implemented and why.
5. Exact commands to run backend, agent, and mobile app.
6. How to pair the phone and first PC.
7. How to enroll a second PC.
8. How remote connectivity works and its prerequisites.
9. Test results and build artifacts.
10. Security limitations and remaining risks.
11. Any user actions still required.

Do not say “everything is done” if any acceptance item is unchecked.

**Begin by inspecting the repository, writing the implementation plan, and implementing M0 and M1. Continue through the milestones without replacing working code with mockups.**
