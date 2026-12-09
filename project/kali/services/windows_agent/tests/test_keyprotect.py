import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from winutil import IS_WIN, posix_only
from kali_agent import identity, keyprotect as kp
from kali_protocol.crypto import KeyPair

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
ENV = dict(os.environ, PYTHONPATH=os.pathsep.join(os.path.join(ROOT, p) for p in ("packages/protocol", "services/control_plane", "services/windows_agent")))
FAST = lambda pw="correct horse battery": kp.PassphraseProtector(pw, n=2**14)  # noqa: E731


class PassphraseProtectorTests(unittest.TestCase):
    def test_roundtrip_and_randomised_ciphertext(self):
        p = FAST()
        a, b = p.protect(b"secret"), p.protect(b"secret")
        self.assertNotEqual(a, b)  # fresh salt+nonce each time
        self.assertEqual((p.unprotect(a), p.unprotect(b)), (b"secret", b"secret"))
        self.assertNotIn(b"secret", a)

    def test_wrong_passphrase_and_tampering_are_detected(self):
        blob = FAST().protect(b"secret")
        with self.assertRaises(kp.KeyProtectionError):
            FAST("a different passphrase").unprotect(blob)
        for i in (5, 25, 40, len(blob) - 1):  # salt, nonce, ciphertext, tag
            bad = bytearray(blob); bad[i] ^= 1
            with self.assertRaises(kp.KeyProtectionError, msg=f"byte {i}"):
                FAST().unprotect(bytes(bad))
        with self.assertRaises(kp.KeyProtectionError):
            FAST().unprotect(blob[:20])

    def test_rejects_weak_passphrase_and_hostile_kdf_parameters(self):
        for weak in ("", "short"):
            with self.assertRaises(kp.KeyProtectionError):
                kp.PassphraseProtector(weak)
        blob = bytearray(FAST().protect(b"x")); blob[:4] = (2**30).to_bytes(4, "big")  # attacker-chosen huge scrypt N (memory DoS)
        with self.assertRaises(kp.KeyProtectionError):
            FAST().unprotect(bytes(blob))

    def test_dpapi_unavailable_off_windows(self):
        if IS_WIN:
            self.skipTest("on Windows")
        with self.assertRaises(kp.KeyProtectionError):
            kp.DpapiProtector()

    def test_select_protector(self):
        with mock.patch.object(sys, "platform", "linux"):
            self.assertEqual(kp.select_protector("auto").name, "none")
        with mock.patch.dict(os.environ, {"KALI_KEY_PASSPHRASE": "long enough pass"}):
            self.assertEqual(kp.select_protector("auto", portable=True).name, "passphrase")
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("KALI_KEY_PASSPHRASE", None)
            with self.assertRaises(kp.KeyProtectionError):
                kp.select_protector("passphrase")
        self.assertEqual(kp.select_protector("passphrase", passphrase_provider=lambda: "typed at prompt").name, "passphrase")


class KeyFileTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def key_text(self):
        with open(os.path.join(self.d, identity.KEY_FILE), "rb") as f:
            return f.read()

    def test_new_key_is_never_stored_in_plaintext_and_reloads(self):
        k1 = identity.load_or_create_key(self.d, FAST())
        raw = self.key_text()
        self.assertNotIn(b"PRIVATE KEY", raw)
        self.assertEqual(json.loads(raw)["protector"], "passphrase")
        self.assertEqual(identity.load_or_create_key(self.d, FAST()).public_b64, k1.public_b64)
        self.assertFalse([f for f in os.listdir(self.d) if f.endswith(".tmp")])  # atomic write left nothing behind
        self.assertFalse(os.path.exists(os.path.join(self.d, identity.LEGACY_PEM)))

    @posix_only
    def test_key_file_is_owner_only(self):
        identity.load_or_create_key(self.d, FAST())
        self.assertEqual(os.stat(os.path.join(self.d, identity.KEY_FILE)).st_mode & 0o777, 0o600)

    def test_wrong_passphrase_cannot_load(self):
        identity.load_or_create_key(self.d, FAST())
        with self.assertRaises(kp.KeyProtectionError):
            identity.load_or_create_key(self.d, FAST("not the passphrase"))

    def test_protector_mismatch_is_refused_not_silently_downgraded(self):
        identity.load_or_create_key(self.d, FAST())
        with self.assertRaises(kp.KeyProtectionError) as cm:
            identity.load_or_create_key(self.d, kp.NoneProtector())
        self.assertIn("--key-protector passphrase", str(cm.exception))
        self.assertIn(b"passphrase", self.key_text())  # file untouched

    def test_corrupt_key_file_is_reported(self):
        identity.load_or_create_key(self.d, FAST())
        with open(os.path.join(self.d, identity.KEY_FILE), "wb") as f:
            f.write(b"{not json")
        with self.assertRaises(kp.KeyProtectionError):
            identity.load_or_create_key(self.d, FAST())

    def test_legacy_plaintext_key_is_migrated_and_destroyed(self):
        legacy = KeyPair.generate()
        lp = os.path.join(self.d, identity.LEGACY_PEM)
        with open(lp, "wb") as f:
            f.write(legacy.to_pem())
        migrated = identity.load_or_create_key(self.d, FAST())
        self.assertEqual(migrated.public_b64, legacy.public_b64)  # same identity: the PC stays paired
        self.assertFalse(os.path.exists(lp))
        self.assertNotIn(b"PRIVATE KEY", self.key_text())
        self.assertEqual(identity.load_or_create_key(self.d, FAST()).public_b64, legacy.public_b64)

    def test_failed_migration_keeps_the_original_key(self):
        legacy = KeyPair.generate()
        lp = os.path.join(self.d, identity.LEGACY_PEM)
        with open(lp, "wb") as f:
            f.write(legacy.to_pem())

        class Corrupting(kp.NoneProtector):
            name = "none"

            def unprotect(self, blob):
                return b"garbage"

        with self.assertRaises(kp.KeyProtectionError):
            identity.load_or_create_key(self.d, Corrupting())
        self.assertTrue(os.path.exists(lp))  # never destroy the only copy unless the replacement verifiably works
        self.assertFalse(os.path.exists(os.path.join(self.d, identity.KEY_FILE)))
        # and the agent is not stuck: a later start with a working protector still migrates the intact legacy key
        self.assertEqual(identity.load_or_create_key(self.d, FAST()).public_b64, legacy.public_b64)


class PortableModeTests(unittest.TestCase):
    def run_agent(self, cwd, home, *args, pw="portable pass 123"):
        env = dict(ENV, HOME=home, KALI_KEY_PASSPHRASE=pw)
        for k in ("LOCALAPPDATA", "KALI_AGENT_DATA_DIR", "KALI_PORTABLE", "APPDATA", "USERPROFILE"):
            env.pop(k, None)
        if IS_WIN:
            env["USERPROFILE"] = home
        return subprocess.run([sys.executable, "-m", "kali_agent", "--portable", *args], cwd=cwd, env=env, capture_output=True, text=True, timeout=60)

    def test_portable_keeps_everything_in_one_folder_and_nothing_elsewhere(self):
        cwd, home = tempfile.mkdtemp(), tempfile.mkdtemp()
        r = self.run_agent(cwd, home, "status")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(sorted(os.listdir(cwd)), ["KALI-Data"])
        files = os.listdir(os.path.join(cwd, "KALI-Data"))
        self.assertIn("agent_key.json", files); self.assertIn("agent.db", files)
        self.assertEqual(os.listdir(home), [])  # no stray writes to the user profile
        with open(os.path.join(cwd, "KALI-Data", "agent_key.json"), "rb") as f:
            self.assertEqual(json.loads(f.read())["protector"], "passphrase")
        again = self.run_agent(cwd, home, "status")  # same folder + same passphrase = same identity
        self.assertEqual(again.returncode, 0)

    def test_moving_the_folder_keeps_working_but_wrong_passphrase_does_not(self):
        cwd, home = tempfile.mkdtemp(), tempfile.mkdtemp()
        self.assertEqual(self.run_agent(cwd, home, "status").returncode, 0)
        cwd2 = tempfile.mkdtemp()
        import shutil
        shutil.copytree(os.path.join(cwd, "KALI-Data"), os.path.join(cwd2, "KALI-Data"))  # "copy the USB stick to another PC"
        self.assertEqual(self.run_agent(cwd2, home, "status").returncode, 0)
        bad = self.run_agent(cwd2, home, "status", pw="the wrong passphrase")
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn("key protection error", bad.stderr)
        self.assertNotIn("Traceback", bad.stderr)

    def test_portable_without_a_passphrase_fails_clearly(self):
        cwd, home = tempfile.mkdtemp(), tempfile.mkdtemp()
        env = dict(ENV, HOME=home); env.pop("KALI_KEY_PASSPHRASE", None)
        r = subprocess.run([sys.executable, "-m", "kali_agent", "--portable", "status"], cwd=cwd, env=env, capture_output=True, text=True, timeout=60, input="")
        self.assertNotEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()
