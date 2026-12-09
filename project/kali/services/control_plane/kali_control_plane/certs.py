"""Local certificate authority for remote access over HTTPS.

Creates ca.pem (install this on your phone) + server.pem/server.key (used by the control plane). The CA is NAME-CONSTRAINED to the
hosts you list, so even if ca.key leaked it could not impersonate any other website on a phone that trusts it.
Usage: python -m kali_control_plane.certs --host 192.168.1.20 --dns my-pc.local --out ./certs"""
from __future__ import annotations

import argparse
import datetime as dt
import ipaddress
import os

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID


def _write(path: str, data: bytes, private: bool) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600 if private else 0o644)
    with os.fdopen(fd, "wb") as f:
        f.write(data)


def generate(out_dir: str, ips=(), dns=(), leaf_days: int = 397, ca_days: int = 1825) -> dict:
    if not ips and not dns:
        raise ValueError("give at least one --host (IP) or --dns name")
    os.makedirs(out_dir, exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=5)
    ip_objs = [ipaddress.ip_address(i) for i in ips]
    ca_key, leaf_key = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "KALI Local CA"), x509.NameAttribute(NameOID.ORGANIZATION_NAME, "KALI")])
    constraints = x509.NameConstraints(
        permitted_subtrees=[*[x509.DNSName(d) for d in dns], *[x509.IPAddress(ipaddress.ip_network(f"{i}/{32 if i.version == 4 else 128}")) for i in ip_objs]],
        excluded_subtrees=None)
    ca = (x509.CertificateBuilder().subject_name(ca_name).issuer_name(ca_name).public_key(ca_key.public_key()).serial_number(x509.random_serial_number())
          .not_valid_before(now).not_valid_after(now + dt.timedelta(days=ca_days))
          .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
          .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
          .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
          .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
          .add_extension(constraints, critical=True)
          .sign(ca_key, hashes.SHA256()))
    san = x509.SubjectAlternativeName([*[x509.DNSName(d) for d in dns], *[x509.IPAddress(i) for i in ip_objs]])
    leaf = (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, (list(dns) or [str(ips[0])])[0])]))
            .issuer_name(ca_name).public_key(leaf_key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now).not_valid_after(now + dt.timedelta(days=leaf_days))
            .add_extension(san, critical=False).add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(leaf_key.public_key()), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
            .add_extension(x509.KeyUsage(True, False, False, False, False, False, False, False, False), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .sign(ca_key, hashes.SHA256()))
    pem, key_pem = serialization.Encoding.PEM, lambda k: k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    paths = {n: os.path.join(out_dir, n) for n in ("ca.pem", "ca.key", "server.pem", "server.key")}
    _write(paths["ca.pem"], ca.public_bytes(pem), False)
    _write(paths["ca.key"], key_pem(ca_key), True)
    _write(paths["server.pem"], leaf.public_bytes(pem), False)
    _write(paths["server.key"], key_pem(leaf_key), True)
    return paths


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="kali_control_plane.certs", description=__doc__.split("\n")[0])
    ap.add_argument("--host", action="append", default=[], help="IP address the phone/agent will connect to (repeatable)")
    ap.add_argument("--dns", action="append", default=[], help="DNS name, e.g. my-pc.tailnet.ts.net (repeatable)")
    ap.add_argument("--out", default="./kali-certs")
    a = ap.parse_args(argv)
    p = generate(a.out, a.host, a.dns)
    print(f"Wrote {p['ca.pem']} (install on your phone), {p['server.pem']} / {p['server.key']} (use with --tls-cert/--tls-key).")
    print(f"KEEP {p['ca.key']} PRIVATE (or delete it: you only need it to issue a new server certificate).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
