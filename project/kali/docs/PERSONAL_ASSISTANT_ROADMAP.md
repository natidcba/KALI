# KALI Personal Assistant — Capability Roadmap

**Status:** Product direction approved; staged implementation required.  
**Target phone:** Samsung Galaxy A31, Android 12.  
**Companion:** User-enrolled Windows PCs.

## Product promise

KALI should feel like one continuous personal assistant, not a collection of disconnected buttons. The user can speak or type naturally, ask questions, get advice, plan work, set reminders, search supported information, and request actions on the phone or an enrolled PC. KALI must distinguish conversation from commands, explain its understanding, and report only verified outcomes.

KALI is not literally able to do everything. Its abilities are defined by supported integrations, operating-system permissions, the user's chosen settings, network availability, and the capabilities of the connected device. It must clearly say when an action is unavailable.

## Interaction and identity

- Configurable assistant display name (default: KALI).
- Configurable wake phrase (default: "Hey KALI") and configurable spoken greeting (default: "Hey Nati").
- Configurable sleep phrase, voice, speech rate, pitch, language, and response verbosity.
- Typed chat and push-to-talk are baseline interaction modes.
- Conversation mode supports follow-up questions and advice without interpreting every sentence as an action.
- Command mode extracts an intent, checks required permissions, asks for missing details, and proposes actions.
- Optional wake-word mode is a separate, opt-in Android foreground service with a persistent notification, clear microphone state, battery controls, and a one-tap stop switch. It must never claim to listen while disabled or stopped.
- No hidden recording, keylogging, or reading arbitrary text fields. Text can be shared with KALI explicitly, pasted, dictated, or accessed through an explicitly enabled and policy-compliant accessibility feature with a persistent disclosure.

## AI and personal context

- Provider abstraction: local model first where practical, optional user-configured cloud provider, deterministic fallback.
- Natural conversation, explanations, study/work assistance, brainstorming, planning, and advice.
- Conversation history with controls to inspect, export, and delete.
- User-approved memory: KALI may suggest a memory, but the user controls whether to save, edit, or remove it. A first local-only memory manager now supports explicit remember commands and manual review/edit/delete; remote AI context-sharing remains a separate opt-in milestone.
- Context-aware responses use only information the user has authorized.
- Calendar and task integrations must use official APIs or local reminder facilities; KALI asks before creating, changing, or deleting events.
- Reminder notifications include snooze, complete, and edit actions.

## Phone action layer

- Launch installed apps through Android package launch intents and supported deep links.
- Search the web by opening a user-visible browser/search result; distinguish Google search from ChatGPT conversation/search.
- Use Android sharesheet, MediaStore, and Storage Access Framework for user-selected content.
- Use Android notification and media APIs where supported.
- Optional AccessibilityService is user-enabled, clearly explained, scoped to supported UI actions, and never used to bypass login, secure screens, payment confirmation, or other security controls.
- No unrestricted access to other apps' private databases, passwords, or protected content.
- Each action has a typed tool schema, permission check, risk level, confirmation policy, and audit entry.

## PC and file actions

- Each PC is enrolled by its owner and separately revocable.
- Launch only owner-allowlisted applications; open approved URLs; inspect system status; search/open files only inside user-approved folders.
- File organization is preview-first with collision checks, explicit confirmation, and rollback where supported.
- No arbitrary shell execution, stealth persistence, credential access, or commands against unpaired devices.
- Remote screen/keyboard/mouse control, if ever added, requires a visible, explicitly approved session.

## Camera and visual understanding

- Still-photo scan baseline: OCR, image labels, and object detection on-device.
- Later vision assistant: user-selected photo or live camera session with a visible indicator; answer questions about objects, labels, packaging, and scenes.
- Product/model identification (for example, an iPhone generation) must return a confidence level and explain visual clues; do not invent exact model, specifications, or measurements from an ambiguous image.
- Physical dimensions require a known scale reference, calibration, or depth/measurement hardware; a normal photo alone cannot reliably determine exact size.
- Food recognition may estimate likely food/ingredients and provide general nutrition context. It must label uncertainty and must not claim exact ingredients, allergens, or nutrient amounts without reliable source data.

## Delivery milestones

### A — Reliable assistant foundation
1. Inspect and stabilize the existing chat/provider pipeline.
2. Separate conversation replies from typed action proposals.
3. Add configurable assistant identity and local preferences.
4. Implement reliable local phone actions: launch supported apps, open search URLs, share selected content.
5. Show action preview, confirmation when required, execution result, and activity history.
6. Add tests for intent parsing, permission denial, unknown apps, and failed launches.

### B — Personal assistant
1. Add persistent conversation history and user-controlled memory.
2. Add reminders and recurring schedules with Android notifications.
3. Add calendar/task integrations only through approved APIs and explicit account connection.
4. Add planning flows and follow-up context.

### C — Background voice
1. Keep push-to-talk as reliable baseline.
2. Implement opt-in foreground microphone service only after checking Android 12+ service types, permissions, notification behavior, battery impact, and device-specific restrictions.
3. Add configurable wake/sleep phrases and greeting.
4. Test on the actual Galaxy A31; never label the feature always-on until real-device testing confirms it.

### D — Vision assistant
1. Improve still-image object and product recognition.
2. Add confidence-aware model identification and grounded lookup.
3. Add food label/ingredient/nutrition assistance with uncertainty and safety boundaries.
4. Add visible live-camera sessions only after performance and privacy testing.

### E — Cross-device completion
1. Finish phone-to-PC pairing and agent enrollment.
2. Extend allowlisted PC app and approved-folder tools.
3. Add reliable offline/online state, retries, and action results.
4. Add multi-PC selection and secure file workflows.

## Definition of done

A feature is not complete because its screen exists or its CI build passes. It is complete only when:
- the real action is implemented behind a typed, permission-checked interface;
- success and failure are surfaced accurately;
- automated tests cover the expected and denied paths;
- privacy and permission behavior are documented;
- the target phone/PC has been physically tested where hardware behavior matters.

CI success is not proof of wake-word reliability, app launching, background operation, camera accuracy, or end-to-end device pairing.
