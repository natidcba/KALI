# Installing the KALI phone app (web app) on Android

**Not yet verified on a real phone.** The steps below are standard Android/Chrome behaviour; the app itself is tested in desktop Chromium emulating a phone.
Web apps need HTTPS (camera/mic/crypto/service-worker require a secure context). Pick ONE way to get HTTPS:

**A. Same Wi-Fi, your own CA (name-constrained, so it can't impersonate other sites)**
1. On the PC: `python -m kali_control_plane.certs --host <PC LAN IP> --out certs`
2. Start: `python -m kali_control_plane --host <PC LAN IP> --tls-cert certs/server.pem --tls-key certs/server.key`
3. Copy `certs/ca.pem` to the phone and install it: Settings -> Security -> Encryption & credentials -> Install a certificate -> CA certificate.
4. Enroll the agent with `--server https://<PC LAN IP>:8765 --ca-file certs/ca.pem`.

**B. Anywhere, via Tailscale (no certificate installation)**: install Tailscale on PC + phone, run `tailscale cert <pc-name>.<tailnet>.ts.net`,
start the control plane with that cert/key and `--host` set to the Tailscale IP, and use that name in the URL. (Not tested.)

Then on the phone open `https://<host>:8765/app/` in Chrome -> menu -> **Install app** (or Add to Home screen). Pair with the code from `kali_agent pair`.

Limits of a web app: no automatic PC discovery, hands-free "Hey <name>" only while the app is open on screen, speech quality depends on the phone's installed voices.
