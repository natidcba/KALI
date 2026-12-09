# Android Platform Constraints

KALI must be honest about Android's security model.

- Launching apps is possible where package intents/deep links are available.
- Searching inside third-party apps requires an official API, supported deep link, or user-enabled accessibility workflow; it is not universally available.
- Private databases and messages belonging to other apps are not generally accessible.
- Use MediaStore and Storage Access Framework for user files and media.
- AccessibilityService requires explicit user enablement and a transparent user-facing purpose. Never use it to bypass security prompts or extract protected content.
- Background microphone and foreground-service rules vary by Android version and OEM. Push-to-talk is the dependable default.
- Wake word is optional and must show clear listening state, persistent notification where required, pause controls, and battery impact.
- OEM battery optimization can interrupt background tasks.
