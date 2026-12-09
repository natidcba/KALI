"""Runs ONLY on Windows (CI: .github/workflows/ci.yml, job `test` on windows-latest). It has never been run by the author:
the Linux build environment cannot execute DPAPI. If this file fails on Windows, DPAPI protection is NOT verified."""
import os
import tempfile
import unittest

from winutil import windows_only
from kali_agent import identity, keyprotect as kp


@windows_only
class DpapiTests(unittest.TestCase):
    def test_roundtrip(self):
        p = kp.DpapiProtector()
        blob = p.protect(b"private key bytes")
        self.assertNotIn(b"private key bytes", blob)
        self.assertEqual(p.unprotect(blob), b"private key bytes")

    def test_tampered_blob_fails(self):
        p = kp.DpapiProtector()
        blob = bytearray(p.protect(b"x" * 64)); blob[len(blob) // 2] ^= 1
        with self.assertRaises(kp.KeyProtectionError):
            p.unprotect(bytes(blob))

    def test_application_entropy_is_enforced(self):
        p = kp.DpapiProtector()
        blob = p.protect(b"secret")
        old = kp.ENTROPY
        try:
            kp.ENTROPY = b"some-other-application"
            with self.assertRaises(kp.KeyProtectionError):
                p.unprotect(blob)
        finally:
            kp.ENTROPY = old

    def test_default_on_windows_is_dpapi_and_key_file_has_no_plaintext(self):
        self.assertEqual(kp.select_protector("auto").name, "dpapi")
        d = tempfile.mkdtemp()
        k = identity.load_or_create_key(d)
        with open(os.path.join(d, identity.KEY_FILE), "rb") as f:
            raw = f.read()
        self.assertIn(b'"dpapi"', raw); self.assertNotIn(b"PRIVATE KEY", raw)
        self.assertEqual(identity.load_or_create_key(d).public_b64, k.public_b64)


if __name__ == "__main__":
    unittest.main()
