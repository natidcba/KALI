"""python -m kali_control_plane --data-dir DIR [--host 127.0.0.1 --port 8765 --tls-cert C --tls-key K]"""
import argparse
import asyncio
import logging
import os
import sys

from .server import build_server, load_or_create_secrets


def default_data_dir() -> str:
    if os.environ.get("KALI_DATA_DIR"):
        return os.environ["KALI_DATA_DIR"]
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share")
    return os.path.join(base, "KALI", "cp")


async def _run(args):
    srv = build_server(args.data_dir)
    port = await srv.start(args.host, args.port, args.tls_cert, args.tls_key)
    scheme = "https" if args.tls_cert else "http"
    print(f"KALI control plane listening on {scheme}://{args.host}:{port}  (data: {args.data_dir})", flush=True)
    print(f"Agent enrollment token file: {os.path.join(args.data_dir, 'enroll_token')}  (keep it private)", flush=True)
    if args.discovery:
        from .discovery import cert_fingerprint, start_discovery
        if not args.advertise_url:
            raise RuntimeError("--discovery needs --advertise-url (the URL phones should use, e.g. https://192.168.1.20:8765)")
        await start_discovery("0.0.0.0", args.discovery_port, args.discovery_name or os.uname().nodename if hasattr(os, "uname") else "KALI",
                              args.advertise_url, cert_fingerprint(args.tls_cert))
        print(f"LAN discovery on UDP {args.discovery_port}: announcing {args.advertise_url} (name, URL and certificate fingerprint only)", flush=True)
    try:
        await asyncio.Event().wait()
    finally:
        await srv.stop()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="kali_control_plane")
    ap.add_argument("--data-dir", default=default_data_dir())
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--tls-cert")
    ap.add_argument("--tls-key")
    ap.add_argument("--discovery", action="store_true", help="answer LAN discovery probes (opt-in)")
    ap.add_argument("--advertise-url"); ap.add_argument("--discovery-name"); ap.add_argument("--discovery-port", type=int, default=8766)
    ap.add_argument("--print-enroll-token", action="store_true", help="print the owner's agent-enrollment token and exit")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if args.print_enroll_token:
        print(load_or_create_secrets(args.data_dir)[1])
        return 0
    try:
        asyncio.run(_run(args))
    except RuntimeError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
