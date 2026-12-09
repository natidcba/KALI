# KALI local memory

## Current behavior

- Memory is stored on the Android phone in the app's SharedPreferences store.
- The user can add, edit, and delete individual notes in the **KALI memory** screen.
- The voice/chat input accepts explicit save requests such as:
  - "Hey Kali, remember that I prefer short explanations."
  - "Remember I like step-by-step examples."
  - "Save this: my preferred study method is practice questions."
- The user can ask "What do you remember?" or "Show my memories" to hear up to eight saved notes.
- A maximum of 50 notes is allowed; each note is limited to 500 characters.
- Nothing is inferred and saved silently. Only an explicit remember/save command or a note entered in the memory screen creates a memory.

## Privacy and current limitations

- These notes stay on this phone. They are not currently synced to a PC, included in remote AI chat requests, or uploaded to a server.
- This means the current memory feature can save and recall notes locally, but the remote AI model does not yet automatically use them to personalize open-ended answers.
- Remote memory use needs a separately explained opt-in setting, a secure API contract, and controls to inspect and revoke what is shared.
- SharedPreferences is app-local storage, not encrypted memory. Do not store passwords, recovery codes, payment details, or other secrets here.
- Removing the app or clearing its app data may remove these local notes.

## Verification

Automated tests cover add/list/update/delete, empty and oversized input rejection, and explicit remember-command parsing. Flutter CI and Android APK CI have not yet produced usable job logs or a verified APK in the current GitHub Actions runs. Physical testing on the Galaxy A31 remains outstanding.
