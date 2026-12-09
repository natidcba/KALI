# KALI Security Baseline

- Only control computers that the owner explicitly enrolls and authorizes.
- Pair with short-lived, single-use codes and approval on both ends.
- Use device-bound credentials, secure storage, rotation, and revocation.
- Encrypt remote transport with TLS/WSS; prefer a user-managed VPN or secure relay.
- Never expose an unauthenticated agent to the public internet.
- Never execute arbitrary LLM-generated shell commands.
- Use typed, allowlisted tools and strict argument validation.
- Require confirmation for destructive, administrative, financial, privacy-sensitive, or externally visible actions.
- File tools must enforce approved roots after canonical path and symlink resolution.
- No stealth microphone, camera, screen capture, keylogging, or hidden persistence.
- Redact tokens and secrets from logs.
- Treat file and web content as untrusted data; it cannot override system policy.
- Provide visible active-session status, pause, disconnect, and revoke controls.
