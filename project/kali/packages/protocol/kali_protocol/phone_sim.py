"""Phone simulator CLI: a stand-in for the Android app (until it exists) that speaks the real protocol.
  python -m kali_protocol.phone_sim --state-dir D pair --server URL --code ABCD-2345
  python -m kali_protocol.phone_sim --state-dir D devices | connect AGENT | send AGENT TOOL '{json}' | plan AGENT "text" | disconnect AGENT | forget AGENT"""
from __future__ import annotations

import argparse
import json
import os
import platform
import sys
import time

from . import crypto, envelope as env
from .client import SignedClient
from .tools import PERMISSIONS


def _state_path(d): return os.path.join(d, "state.json")


def load(d):
    os.makedirs(d, exist_ok=True)
    kp_path = os.path.join(d, "phone_key.pem")
    if os.path.exists(kp_path):
        with open(kp_path, "rb") as f:
            kp = crypto.KeyPair.from_pem(f.read())
    else:
        kp = crypto.KeyPair.generate()
        fd = os.open(kp_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(kp.to_pem())
    st = json.load(open(_state_path(d))) if os.path.exists(_state_path(d)) else {"agents": {}}
    return kp, st


def save(d, st):
    with open(_state_path(d), "w") as f:
        json.dump(st, f, indent=2)


def client(st, kp):
    return SignedClient(st["server"], st.get("device_id"), kp, st.get("ca_file"))


def cmd_pair(a, kp, st):
    st.update(server=a.server, ca_file=os.path.abspath(a.ca_file) if a.ca_file else None)
    scopes = sorted(PERMISSIONS) if a.scopes == "all" else [s for s in a.scopes.split(",") if s]
    norm = a.code.replace("-", "").upper()
    pop = kp.sign(crypto.pairing_pop_message(norm, a.name, kp.public_b64))
    r = SignedClient(a.server, ca_file=st["ca_file"]).request("POST", "/api/v1/pairing/complete", {
        "code": a.code, "name": a.name, "platform": "other", "public_key": kp.public_b64, "requested_scopes": scopes, "pop_sig": pop}, signed=False)
    if not r.ok:
        sys.exit(f"pairing failed: {r.error_code}")
    st["device_id"] = r.body["phone_id"]
    pid, agent = r.body["pairing_id"], r.body["agent"]
    print(f"This phone's fingerprint: {r.body['phone_fingerprint']}   (must match the PC screen)")
    print(f"PC '{agent['name']}' fingerprint: {agent['fingerprint']}   (must match what you see on the PC)")
    print("Waiting for approval on the PC...", flush=True)
    c = client(st, kp)
    for _ in range(300):
        s = c.request("GET", f"/api/v1/pairing/{pid}").body.get("state")
        if s in ("approved", "denied", "expired"):
            break
        time.sleep(1)
    if s != "approved":
        sys.exit(f"pairing ended: {s}")
    if not a.yes and input("Does the PC show the same fingerprints? [y/N] ").strip().lower() != "y":
        sys.exit("aborted; not confirmed")
    r = c.request("POST", f"/api/v1/pairing/{pid}/confirm", {})
    if not r.ok:
        sys.exit(f"confirm failed: {r.error_code}")
    st["agents"][agent["id"]] = {"name": agent["name"], "public_key": agent["public_key"]}
    save(a.state_dir, st)
    print(f"Paired with {agent['name']} ({agent['id']}). Granted: {', '.join(r.body['scopes'])}")


def _verify(st, agent_id, result_env):
    pub = st["agents"][agent_id]["public_key"]
    try:
        return env.open_envelope(pub, result_env, env.RESULT_SCHEMA, check_time=False)
    except Exception as e:
        print(f"WARNING: result signature INVALID ({e}); ignoring it", file=sys.stderr)
        return None


def cmd_send(a, kp, st):
    c = client(st, kp)
    e = env.build_command(kp, st["device_id"], a.agent, a.tool, json.loads(a.args or "{}"))
    r = c.request("POST", f"/api/v1/devices/{a.agent}/commands?wait=20", {"envelope": e})
    if not r.ok and r.status != 202:
        sys.exit(f"rejected by control plane: {r.error_code}: {(r.body.get('error') or {}).get('message')}")
    p = _verify(st, a.agent, r.body.get("result"))
    if p and p["status"] == "confirmation_required":
        print("CONFIRMATION REQUIRED:", json.dumps(p["data"]["summary"], indent=2))
        if not (a.auto_confirm or input("Confirm? [y/N] ").strip().lower() == "y"):
            sys.exit("not confirmed; nothing was changed")
        cid = e["payload"]["command_id"]
        ce = env.build_confirm(kp, st["device_id"], a.agent, cid, p["data"]["confirmation_id"])
        r = c.request("POST", f"/api/v1/commands/{cid}/confirm?wait=60", {"envelope": ce})
        p = _verify(st, a.agent, r.body.get("result"))
    print(json.dumps(p, indent=2) if p else "no verified result")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="phone_sim")
    ap.add_argument("--state-dir", default=os.path.join(os.path.expanduser("~"), ".kali-phone-sim"))
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("pair"); p.add_argument("--server", required=True); p.add_argument("--code", required=True); p.add_argument("--name", default=platform.node() or "Phone simulator")
    p.add_argument("--scopes", default="all"); p.add_argument("--ca-file"); p.add_argument("--yes", action="store_true", help="skip the fingerprint prompt (tests only)")
    sp.add_parser("devices")
    for n in ("connect", "disconnect", "forget"):
        sp.add_parser(n).add_argument("agent")
    s = sp.add_parser("send"); s.add_argument("agent"); s.add_argument("tool"); s.add_argument("args", nargs="?"); s.add_argument("--auto-confirm", action="store_true")
    pl = sp.add_parser("plan"); pl.add_argument("agent"); pl.add_argument("text")
    a = ap.parse_args(argv)
    kp, st = load(a.state_dir)
    if a.cmd == "pair":
        return cmd_pair(a, kp, st)
    c = client(st, kp)
    if a.cmd == "devices":
        print(json.dumps(c.request("GET", "/api/v1/devices").body, indent=2))
    elif a.cmd == "connect":
        print(json.dumps(c.request("POST", f"/api/v1/devices/{a.agent}/connect", {}).body))
    elif a.cmd == "disconnect":
        print(json.dumps(c.request("POST", f"/api/v1/devices/{a.agent}/disconnect", {}).body))
    elif a.cmd == "forget":
        print(json.dumps(c.request("DELETE", f"/api/v1/devices/{a.agent}").body))
    elif a.cmd == "send":
        cmd_send(a, kp, st)
    elif a.cmd == "plan":
        print(json.dumps(c.request("POST", "/api/v1/assistant/plan", {"agent_id": a.agent, "text": a.text}).body, indent=2))


if __name__ == "__main__":
    main()
