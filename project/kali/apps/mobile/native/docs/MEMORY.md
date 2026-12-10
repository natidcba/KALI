# KALI memory

## Current behavior

KALI supports two separate memory locations:

- **KALI server memory:** When the phone is paired and the control plane is reachable, explicit "remember that ..." voice/chat requests are saved to the server for that phone. The server uses those notes in normal AI replies while "Use saved memories in AI replies" is enabled.
- **Phone-only memory:** If the phone is not paired or the server is unavailable, explicit remember/save requests can be kept locally in the app. Notes entered in the "Memories stored only on this phone" section also stay local.

The KALI memory screen lets the user:
- Add, edit, and delete server memories when paired.
- Turn server memory use on or off without deleting the saved notes.
- Add, edit, and delete phone-only notes.
- Clear all phone-only memories or all server memories after a separate confirmation.
- Refresh server memory from the control plane.

Supported voice/chat phrases include:
- "Hey Kali, remember that I prefer short explanations."
- "Remember I like step-by-step examples."
- "What do you remember?"
- "Show my memories."

A maximum of 50 notes and 500 characters per note is enforced by the respective memory stores. The server only saves memories from explicit remember commands; its chat handler skips memory use in incognito requests. The mobile app's current voice flow does not yet expose an incognito toggle.

## Privacy and limitations

- Server memories are scoped to the paired phone. The server's memory setting controls whether notes are supplied to normal AI replies; turning it off keeps the notes stored but stops their use.
- Server memory text itself is not written into the control-plane audit log; memory add/delete metadata is audited.
- Phone-only notes are not sent to the server.
- Phone-only notes use SharedPreferences, which is app-local storage but not encrypted memory. Clearing phone memories deletes the entire local note collection; clearing server memories deletes the notes stored for the paired phone. Do not store passwords, recovery codes, payment details, or other secrets.
- Server memory depends on the user's own KALI control-plane deployment and its storage/security configuration. It is not automatically synced to every PC.
- Removing the app or clearing its app data may remove phone-only notes.

## Verification

Automated tests cover phone-only add/list/update/delete, input limits, explicit command parsing, and signed remote memory/settings API requests. Flutter CI and Android APK CI have not yet produced usable job logs or a verified APK in the current GitHub Actions runs. Physical testing on the Galaxy A31 remains outstanding.


## Conversational continuity

- The phone stores only the active server conversation ID plus the paired server URL and phone device ID. It does not copy chat messages into local preferences.
- On the next voice-page session, KALI resumes that conversation so the control plane can provide recent turns as context.
- If the paired server or phone identity changes, the saved pointer is cleared rather than reused across profiles.
- The control plane remains authoritative: when server chat history is disabled, its response contains no conversation ID and the phone clears the saved pointer. Incognito chats likewise do not retain a conversation.
- Clearing server conversation history invalidates the conversation on the server; the local pointer is not a backup of that history.
- This improves follow-up context across app restarts, but does not make KALI an always-on listener. Voice capture still requires the user to start push-to-talk.

## Browsing saved conversations

- The Voice page provides a **Conversation history** screen when the phone is connected to its KALI server.
- History is loaded from the signed, phone-scoped control-plane API. The app can list conversations, read up to 500 messages, continue a selected conversation, delete one conversation, or clear all saved conversations.
- Delete-one and clear-all operations require an in-app confirmation. Clearing all history permanently deletes server-side conversations and messages for this phone.
- If the active conversation is deleted, KALI clears its local active-session pointer so the next chat does not try to continue a deleted server record.
- Continuing a saved conversation updates the phone's active conversation pointer; the message content remains on the server.
- Conversation titles can be renamed from the history list or an open conversation. The server validates and stores the title for this phone only.
- An open conversation can be copied to the device clipboard on request. The server currently returns at most 500 messages per read; if a conversation is longer, the copied text and confirmation explicitly identify the export as partial. Clipboard failures are shown in the UI.
- If server history is disabled, conversations may not be retained or appear in this screen.

## Starting a fresh conversation

- The Voice page includes a **New conversation** control, and KALI recognizes explicit requests such as "new chat" and "start a new conversation".
- Starting fresh clears only the active conversation pointer on this phone. The previous server-side conversation is retained and is not deleted.
- The next ordinary AI message creates a new server conversation when history is enabled. When history is disabled or the chat is incognito, no conversation is retained.
