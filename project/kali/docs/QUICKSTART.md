# KALI quick start (control plane + Windows agent + phone simulator)

Every command below is exercised by `tests/test_cli_e2e.py` on Linux. **The Android app does not exist yet**; the
phone simulator (`kali_protocol.phone_sim`) speaks the same protocol the app will use.

Requirements: Python 3.11+ and `pip install -r requirements.txt` (only `cryptography` is mandatory).

```bash
source scripts/env.sh           # Windows: see scripts/setup_windows.ps1 (UNTESTED there)
D=./.kali; URL=http://127.0.0.1:8765
```

**Terminal 1 - control plane** (loopback only; it refuses to bind a public address without TLS):
```bash
python -m kali_control_plane --data-dir $D/cp
```

**Terminal 2 - the PC agent** (the owner's machine):
```bash
python -m kali_agent --data-dir $D/agent enroll --server $URL --token-file $D/cp/enroll_token --name "My PC"
python -m kali_agent --data-dir $D/agent roots add ~/Documents        # approve ONLY folders you want KALI to see
python -m kali_agent --data-dir $D/agent index                        # build the search index
python -m kali_agent --data-dir $D/agent apps discover                # lists candidates; then `apps add ID "Label" PATH`
python -m kali_agent --data-dir $D/agent run                          # stays online; prompts you to approve pairings
```

**Terminal 3 - pair a phone** (the simulator stands in for the app):
```bash
python -m kali_agent --data-dir $D/agent pair                         # prints a one-time code, valid 120 s
python -m kali_protocol.phone_sim --state-dir $D/phone pair --server $URL --code ABCD-2345 --name "My Phone"
#  -> the PC terminal shows the phone name + fingerprint: confirm they match, answer y, then choose the permissions to grant
python -m kali_protocol.phone_sim --state-dir $D/phone devices
python -m kali_protocol.phone_sim --state-dir $D/phone connect AGENT_ID
python -m kali_protocol.phone_sim --state-dir $D/phone send AGENT_ID device.get_status
python -m kali_protocol.phone_sim --state-dir $D/phone send AGENT_ID files.search '{"query":"chemistry","sort":"newest"}'
python -m kali_protocol.phone_sim --state-dir $D/phone plan AGENT_ID "find my latest chemistry pdf"   # proposals only
```

**Owner controls on the PC** (a phone can never change these): `phones`, `revoke-phone ID`, `pause` / `resume`,
`tools list|enable|disable TOOL`, `roots add|remove`, `apps add|remove`, `audit`.

**Optional AI** (otherwise the deterministic command router is used): `KALI_AI_PROVIDER=ollama KALI_OLLAMA_MODEL=llama3.2:3b`
before starting the control plane. The Ollama adapter has only been tested against a fake server, never a real Ollama.

**Phone web app:** with the control plane running, open `http://127.0.0.1:8765/app/` (or see docs/ANDROID_INSTALL.md for a phone), enter the code from `kali_agent pair`.
Try: "open Blinding Lights in Spotify", "open my latest chemistry pdf", "remember that my cat is Luna". Setup tab: rename the assistant, change colour and voice.

**Portable agent:** `KALI_KEY_PASSPHRASE=... python -m kali_agent --portable enroll ...` keeps everything in `./KALI-Data`.

**New in v0.3**
* Power switch: the ON/OFF button in the app header (server-enforced; off = nothing runs, mic released).
* PC voice mode (no phone needed): `python -m kali_agent voice enable` · `voice config --name Aria --voice female` · `voice run --source vosk --model <vosk-model-dir>`
  (try it without a mic: `echo -e "hey kali\nopen lofi in youtube\nbye kali" | python -m kali_agent voice run --no-speak`).
* File transfer: Files tab -> Download / "Send a file to this PC" (lands in `KALI Inbox`, you confirm every upload).
* Discovery: server `--discovery --advertise-url https://<ip>:8765`; then `python -m kali_agent discover`.
* HTTPS for phones: `python -m kali_control_plane.certs --host <ip> --out certs` (see docs/ANDROID_INSTALL.md).

**Run the tests:** `python scripts/run_tests.py` (needs Node for the web tests; the browser test needs Playwright + Chromium and is skipped otherwise)
