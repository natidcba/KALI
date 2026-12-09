"""kali-agent command line. Run `python -m kali_agent --help`."""
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import os
import platform
import sys

from kali_protocol.tools import PERMISSIONS, REGISTRY

from . import __version__
from .identity import default_data_dir
from .keyprotect import KeyProtectionError, select_protector
from .paths import PathError
from .runtime import Runtime, enroll, open_runtime
from .tools import apps as apps_mod
from .tools.context import ToolError
from .transport import AgentTransport


def _need_enrolled(rt: Runtime):
    if not rt.agent_id:
        sys.exit("This PC is not enrolled yet. Run: python -m kali_agent enroll --server URL --token-file FILE")


def cmd_enroll(rt, a):
    token = a.token or (open(a.token_file).read().strip() if a.token_file else os.environ.get("KALI_ENROLL_TOKEN", ""))
    if not token:
        sys.exit("Provide --token-file FILE (preferred), the KALI_ENROLL_TOKEN env var, or --token.")
    did = enroll(rt, a.server, token, a.name or platform.node() or "My PC", a.ca_file)
    print(f"Enrolled as {did}. Next: `run` to go online, then `pair` to get a pairing code.")


def cmd_pair(rt, a):
    _need_enrolled(rt)
    r = rt.client().request("POST", "/api/v1/pairing/challenges", {})
    if not r.ok:
        sys.exit(f"Could not create a pairing code: {r.error_code}")
    ttl = max(0, r.body["expires_at"] - int(dt.datetime.now().timestamp()))
    print(f"\n  Pairing code:  {r.body['code']}   (expires in ~{ttl}s, single use)")
    print(f"  Pairing link:  kali://pair?v=1&server={rt.server_url}&code={r.body['code']}")
    print("\nEnter the code in KALI on your phone. This PC will then show the phone's name and fingerprint")
    print("(in the terminal running `run`) for you to approve. Make sure the fingerprint matches the phone's screen.")


def interactive_pairing_handler(info: dict):
    print("\n=== PAIRING REQUEST ===")
    print(f"  Phone:        {info['name']} ({info['platform']})")
    print(f"  Phone fingerprint: {info['fingerprint']}   <- must match the phone screen")
    print(f"  PC fingerprint:    {info['agent_fingerprint']}   <- must match the PC identity shown on the phone")
    print(f"  Requests:     {', '.join(info['requested_scopes']) or '(nothing)'}")
    if input("Approve this phone? [y/N] ").strip().lower() != "y":
        return False, []
    if input("Grant everything it requested? [y/N] ").strip().lower() == "y":
        return True, info["requested_scopes"]
    chosen = [s.strip() for s in input("Comma-separated permissions to grant: ").split(",") if s.strip()]
    return True, chosen


def cmd_run(rt, a):
    _need_enrolled(rt)

    def on_event(kind, data):
        print(f"[kali] {kind} {json.dumps(data) if data else ''}", flush=True)

    tr = AgentTransport(rt.store, rt.executor, rt.kp, rt.agent_id, rt.server_url, rt.ca_file, interactive_pairing_handler, on_event)
    print(f"KALI agent {__version__} running as {rt.agent_id}. Ctrl+C to stop. (No tray icon yet; this console is the status surface.)")
    try:
        asyncio.run(tr.run_forever())
    except KeyboardInterrupt:
        print("stopped")


def cmd_status(rt, a):
    print(json.dumps({"enrolled": bool(rt.agent_id), "device_id": rt.agent_id, "server": rt.server_url, "paused": rt.store.paused,
                      "roots": [dict(r) for r in rt.indexer.roots(False)], "phones": [{"id": p["phone_id"], "name": p["name"], "state": p["state"]} for p in rt.store.all("SELECT * FROM phones")]},
                     indent=2, default=str))


def cmd_phones(rt, a):
    for p in rt.store.all("SELECT * FROM phones ORDER BY created_at"):
        print(f"{p['phone_id']}  {p['name']:<20} {p['state']:<12} scopes={p['scopes']}")


def cmd_revoke_phone(rt, a):
    ok = rt.store.revoke_phone(a.phone_id)  # local revocation is authoritative and immediate
    rt.store.audit("pairing.revoked_locally", {}, a.phone_id)
    if rt.agent_id and rt.server_url:
        try:
            rt.client().request("DELETE", f"/api/v1/devices/{a.phone_id}", timeout=5)
        except Exception:
            print("(control plane unreachable; the phone is blocked locally regardless)")
    print("revoked" if ok else "no such active phone")


def cmd_roots(rt, a):
    try:
        if a.action == "add":
            rid = rt.indexer.add_root(a.path)
            print(f"Approved folder #{rid}. Run `index {rid}` to build its search index.")
        elif a.action == "remove":
            print("removed" if rt.indexer.remove_root(int(a.path)) else "no such root")
        else:
            for r in rt.indexer.roots(False):
                print(f"#{r['id']} {'on ' if r['enabled'] else 'off'} {r['path']}  last scan: {r['last_scan_at']}")
    except PathError as e:
        sys.exit(f"refused: {e.message}")


def cmd_index(rt, a):
    ids = [a.root_id] if a.root_id else [r["id"] for r in rt.indexer.roots()]
    for i in ids:
        print(i, rt.indexer.scan_root(i))


def cmd_apps(rt, a):
    try:
        if a.action == "add":
            apps_mod.add_app(rt.store, a.app_id, a.label, a.path)
            print("allowlisted")
        elif a.action == "remove":
            rt.store.execute("DELETE FROM apps WHERE app_id=?", (a.app_id,))
            print("removed")
        elif a.action == "discover":
            for c in apps_mod.discover():
                print(f"{c['app_id']:<12} {c['label']:<22} {c['path']}\n   -> python -m kali_agent apps add {c['app_id']} \"{c['label']}\" \"{c['path']}\"")
        else:
            for r in rt.store.all("SELECT * FROM apps ORDER BY app_id"):
                print(f"{r['app_id']:<14}{r['label']:<24}{r['path']}")
    except ToolError as e:
        sys.exit(f"refused: {e.message}")


def cmd_tools(rt, a):
    if a.action in ("enable", "disable"):
        if a.tool not in REGISTRY:
            sys.exit("unknown tool")
        rt.store.set_tool_enabled(a.tool, a.action == "enable")
    for name, t in sorted(REGISTRY.items()):
        print(f"{'ON ' if rt.store.tool_enabled(name) else 'OFF'} {name:<28} risk={t.risk:<6} perm={t.permission:<14} confirm={'yes' if t.requires_confirmation else 'no'}")


def cmd_pause(rt, a):
    rt.store.set_setting("paused", a.action == "pause")
    print("paused: all remote commands are refused" if a.action == "pause" else "resumed")


def cmd_audit(rt, a):
    for r in reversed(rt.store.all("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (a.limit,))):
        print(f"{dt.datetime.fromtimestamp(r['ts']).isoformat(timespec='seconds')}  {r['event']:<30} {r['phone_id'] or '-':<22} {r['details']}")


def cmd_voice(rt, a):
    from .executor import Executor
    from .voice import engines
    from .voice.pcvoice import PcVoice

    ex = rt.executor or Executor(rt.store, rt.ctx, rt.kp, "ag_not_enrolled", rt.clock)
    cfg = PcVoice(rt.store, ex).config()
    if a.action == "status":
        print(json.dumps({**cfg, "tts": engines.make_tts(cfg["profile"]).name, "note": "off by default; only low-risk tools; nothing is recorded"}, indent=2))
        return
    if a.action in ("enable", "disable", "config"):
        patch = {}
        if a.action != "config":
            patch["enabled"] = a.action == "enable"
        if a.name:
            patch["name"] = a.name
        if a.voice:
            patch["profile"] = {"female": "feminine_warm", "male": "masculine_deep", "neutral": "neutral"}[a.voice]
        try:
            print(json.dumps(PcVoice(rt.store, ex).set_config(**patch), indent=2))
        except ValueError as e:
            sys.exit(f"refused: {e}")
        return
    # run
    if not cfg["enabled"]:
        sys.exit("PC voice mode is off. Turn it on first:  python -m kali_agent voice enable")
    tts = None if a.no_speak else engines.make_tts(cfg["profile"])
    pv = PcVoice(rt.store, ex, tts, on_event=lambda kind, data=None: print(f"[voice] {cfg['name']}: {data}" if kind == "say" else f"[voice] {data}", flush=True))
    if a.source == "vosk":
        if not a.model:
            sys.exit("--model PATH (a Vosk model folder) is required for --source vosk")
        source = engines.VoskSource(a.model)
        print("MICROPHONE ON (offline recognition). Nothing is recorded or sent anywhere; while asleep, speech is discarded.", flush=True)
    else:
        source = engines.StdinSource(sys.stdin)
    print(f"PC voice mode running. Say 'Hey {cfg['name']}' to wake, 'Bye {cfg['name']}' to sleep. Ctrl+C to stop.", flush=True)
    pv.start()
    try:
        for text, final in source:
            pv.feed(text, final)
    except KeyboardInterrupt:
        pass
    finally:
        pv.stop()


def cmd_discover(rt, a):
    from kali_protocol import discovery
    found = discovery.discover(a.timeout, a.port, tuple(a.target) or ("255.255.255.255",))
    if not found:
        print("No KALI servers answered. (Discovery must be enabled on the server with --discovery, and UDP broadcast must be allowed on your network.)")
    for f in found:
        print(f"{f['name']:<24} {f['url']}   cert sha256: {f['tls_sha256'] or '(plain http: loopback/dev only)'}")
        print(f"   -> python -m kali_agent enroll --server {f['url']} --token-file <file>")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="kali_agent", description="KALI Windows agent")
    ap.add_argument("--data-dir", default=None, help="default: %%LOCALAPPDATA%%\\KALI\\agent (or ./KALI-Data with --portable)")
    ap.add_argument("--portable", action="store_true", help="keep ALL data in KALI-Data next to the program; key is passphrase-protected")
    ap.add_argument("--key-protector", choices=["auto", "dpapi", "passphrase", "none"], default="auto",
                    help="auto = dpapi on Windows, passphrase with --portable, none elsewhere")
    sp = ap.add_subparsers(dest="cmd", required=True)
    e = sp.add_parser("enroll"); e.add_argument("--server", required=True); e.add_argument("--token"); e.add_argument("--token-file")
    e.add_argument("--name"); e.add_argument("--ca-file", help="PEM certificate to trust for https servers"); e.set_defaults(fn=cmd_enroll)
    sp.add_parser("pair").set_defaults(fn=cmd_pair)
    sp.add_parser("run").set_defaults(fn=cmd_run)
    sp.add_parser("status").set_defaults(fn=cmd_status)
    sp.add_parser("phones").set_defaults(fn=cmd_phones)
    r = sp.add_parser("revoke-phone"); r.add_argument("phone_id"); r.set_defaults(fn=cmd_revoke_phone)
    ro = sp.add_parser("roots"); ro.add_argument("action", choices=["add", "list", "remove"]); ro.add_argument("path", nargs="?"); ro.set_defaults(fn=cmd_roots)
    ix = sp.add_parser("index"); ix.add_argument("root_id", type=int, nargs="?"); ix.set_defaults(fn=cmd_index)
    ap_ = sp.add_parser("apps"); ap_.add_argument("action", choices=["add", "remove", "list", "discover"]); ap_.add_argument("app_id", nargs="?")
    ap_.add_argument("label", nargs="?"); ap_.add_argument("path", nargs="?"); ap_.set_defaults(fn=cmd_apps)
    t = sp.add_parser("tools"); t.add_argument("action", choices=["list", "enable", "disable"], nargs="?", default="list"); t.add_argument("tool", nargs="?"); t.set_defaults(fn=cmd_tools)
    for n in ("pause", "resume"):
        sp.add_parser(n).set_defaults(fn=cmd_pause, action=n)
    vo = sp.add_parser("voice", help="PC voice mode: this PC listens for 'Hey KALI' itself (works with no phone)")
    vo.add_argument("action", choices=["status", "enable", "disable", "config", "run"])
    vo.add_argument("--name"); vo.add_argument("--voice", choices=["female", "male", "neutral"])
    vo.add_argument("--source", choices=["stdin", "vosk"], default="stdin"); vo.add_argument("--model"); vo.add_argument("--no-speak", action="store_true")
    vo.set_defaults(fn=cmd_voice)
    dc = sp.add_parser("discover", help="find KALI servers on the LAN"); dc.add_argument("--timeout", type=float, default=1.5)
    dc.add_argument("--port", type=int, default=8766); dc.add_argument("--target", action="append", default=[]); dc.set_defaults(fn=cmd_discover)
    au = sp.add_parser("audit"); au.add_argument("--limit", type=int, default=30); au.set_defaults(fn=cmd_audit)
    return ap


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    data_dir = a.data_dir or default_data_dir(a.portable)

    def ask():
        import getpass
        configured = os.environ.get("KALI_KEY_PASSPHRASE")
        if configured:
            return configured
        if not sys.stdin.isatty():
            raise KeyProtectionError(
                "A passphrase is required: set KALI_KEY_PASSPHRASE or run interactively."
            )
        return getpass.getpass("KALI key passphrase: ")

    try:
        rt = open_runtime(data_dir, key_protector=select_protector(a.key_protector, a.portable, ask))
    except KeyProtectionError as e:
        sys.exit(f"key protection error: {e}")
    a.fn(rt, a)
    return 0
