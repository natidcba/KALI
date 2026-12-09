# KALI Architecture

## Components
- Flutter Android client.
- Python Windows agent with tray/status UI.
- FastAPI control plane.
- Authenticated WebSocket transport.
- AI provider abstraction (Ollama + test mock).
- Typed tool registry with permission/risk metadata.
- SQLite persistence and FTS5 file index.

## Trust boundaries
The phone, control plane, and each PC agent are separate trust domains. Device discovery does not equal authorization. Each PC agent must approve pairing and must validate every command locally. The LLM is untrusted and cannot execute shell commands or grant permissions.

## Network model
Agents make outbound authenticated connections. Remote use is through a user-managed VPN such as Tailscale or a separately deployed secure relay. Never expose a development server or agent port directly to the public internet.

## MVP topology
Android client <-> FastAPI control plane <-> enrolled Windows agent. Use TLS for remote connections. Local development may use loopback only. Add LAN direct mode only after key-based authentication and certificate validation are implemented.

## Data
SQLite for profile, devices, conversations, memory, audit events, and file metadata. Store file roots locally on the agent; central service should avoid unnecessary absolute path disclosure.
