# KALI Voice

## Personality
Elegant, confident, warm, clear and composed. User requested a feminine voice. Provide selectable voice profiles and rate/pitch controls; do not hard-code a single voice or promise a specific voice quality unsupported by the chosen engine.

## Activation
Push-to-talk is the reliable MVP. “Hey KALI” is opt-in and experimental until verified on the target Android version/device. Never imply the microphone is active when it is not.

## Provider interfaces
- SpeechToTextProvider
- TextToSpeechProvider
- WakeWordProvider

Start with platform speech APIs and Android TTS. Add local Whisper/Piper adapters after device performance, model licensing, and compatibility tests.
