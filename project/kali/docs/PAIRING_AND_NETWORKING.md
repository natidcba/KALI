# Pairing & Networking

## Manual pairing
1. Agent creates a one-time, short-lived pairing challenge.
2. User scans QR or enters code in KALI Mobile.
3. Agent displays requesting phone/device identity and requested scopes.
4. Owner approves on PC; phone confirms.
5. Exchange device-bound credentials/public keys.
6. Record audit event and show device in the list.

## Discovery
mDNS or controlled LAN discovery may advertise a pairing invitation only. Discovery must never automatically trust or authorize a device.

## Remote access
Preferred initial path: user-managed VPN such as Tailscale. Alternative: authenticated WSS relay deployed by the user. No public inbound agent ports. If remote connectivity is unavailable, explain why instead of weakening security.

## Disconnect vs revoke
Disconnect ends the current session. Revoke invalidates device credentials and requires pairing again.
