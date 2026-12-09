import base64
import contextlib
import hashlib
import os
import unittest
from unittest import mock

from harness import AgentEnv, Clock
from kali_agent.tools import transfer
from kali_agent.tools.context import ToolError
from test_executor import ExecBase
from winutil import needs_symlink

PH1, PH2 = "ph_phone000001", "ph_phone000002"


class Base(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.e = AgentEnv(self.clock)
        self.rid = self.e.indexer.add_root(self.e.files)

    def tearDown(self):
        self.e.cleanup()

    @contextlib.contextmanager
    def phone(self, pid=PH1):
        tok = self.e.ctx.caller.set(pid)
        try:
            yield
        finally:
            self.e.ctx.caller.reset(tok)

    def idx(self, rel, content):
        self.e.write(rel, content); self.e.indexer.scan_root(self.rid)
        return self.e.indexer.search(query=os.path.splitext(os.path.basename(rel))[0])[0]["file_id"]


class DownloadTests(Base):
    def fetch(self, fid):
        info = transfer.download_info(self.e.ctx, {"file_id": fid})
        out = b""
        for i in range(info["chunks"]):
            c = transfer.download_chunk(self.e.ctx, {"file_id": fid, "version": info["version"], "index": i})
            out += base64.b64decode(c["data"])
            self.assertEqual(c["last"], i == info["chunks"] - 1)
        return info, out

    def test_multi_chunk_roundtrip_with_hash(self):
        data = os.urandom(transfer.CHUNK * 2 + 12345)
        info, got = self.fetch(self.idx("big payload.pdf", data))
        self.assertEqual((info["chunks"], got), (3, data))
        self.assertEqual(info["sha256"], hashlib.sha256(data).hexdigest())

    def test_empty_and_exact_boundary_files(self):
        self.assertEqual(self.fetch(self.idx("empty one.txt", b""))[1], b"")
        exact = os.urandom(transfer.CHUNK)
        info, got = self.fetch(self.idx("exact edge.txt", exact))
        self.assertEqual((info["chunks"], got), (1, exact))

    def test_file_changing_mid_transfer_is_detected(self):
        fid = self.idx("moving target.txt", b"a" * 1000)
        info = transfer.download_info(self.e.ctx, {"file_id": fid})
        self.e.write("moving target.txt", b"b" * 2000)
        with self.assertRaises(ToolError) as cm:
            transfer.download_chunk(self.e.ctx, {"file_id": fid, "version": info["version"], "index": 0})
        self.assertEqual(cm.exception.code, "file_changed")

    def test_bad_index_unknown_unapproved_excluded_and_oversize(self):
        fid = self.idx("small doc.txt", b"x")
        info = transfer.download_info(self.e.ctx, {"file_id": fid})
        with self.assertRaises(ToolError) as cm:
            transfer.download_chunk(self.e.ctx, {"file_id": fid, "version": info["version"], "index": 5})
        self.assertEqual(cm.exception.code, "bad_index")
        for fid2 in (99999,):
            with self.assertRaises(ToolError):
                transfer.download_info(self.e.ctx, {"file_id": fid2})
        self.e.indexer.set_root_enabled(self.rid, False)
        with self.assertRaises(ToolError):
            transfer.download_info(self.e.ctx, {"file_id": fid})
        self.e.indexer.set_root_enabled(self.rid, True)
        with mock.patch.object(transfer, "MAX_TRANSFER", 0), self.assertRaises(ToolError) as cm:
            transfer.download_info(self.e.ctx, {"file_id": fid})
        self.assertEqual(cm.exception.code, "too_large")

    @needs_symlink
    def test_symlink_swapped_after_indexing_cannot_leak_outside_files(self):
        fid = self.idx("report swap.txt", b"inside")
        outside = os.path.join(self.e.tmp, "secret.txt")
        with open(outside, "w") as f:
            f.write("TOP SECRET")
        p = os.path.join(self.e.files, "report swap.txt")
        os.remove(p); os.symlink(outside, p)
        with self.assertRaises(ToolError) as cm:
            transfer.download_info(self.e.ctx, {"file_id": fid})
        self.assertEqual(cm.exception.code, "outside_approved_root")


def b64(b):
    return base64.b64encode(b).decode()


class UploadTests(Base):
    def begin(self, data, name="photo from phone.png", root=None, phone=PH1):
        with self.phone(phone):
            return transfer.upload_begin(self.e.ctx, {"root_id": root or self.rid, "name": name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()})

    def send(self, uid, data, phone=PH1, start=0):
        with self.phone(phone):
            for n, off in enumerate(range(0, len(data), transfer.CHUNK), start):
                transfer.upload_chunk(self.e.ctx, {"upload_id": uid, "index": n, "data": b64(data[off:off + transfer.CHUNK])})

    def finish(self, uid, phone=PH1):
        with self.phone(phone):
            return transfer.upload_finish(self.e.ctx, {"upload_id": uid})

    def inbox(self):
        d = os.path.join(self.e.files, "KALI Inbox")
        return sorted(os.listdir(d)) if os.path.isdir(d) else []

    def test_happy_path_lands_only_in_the_inbox_and_is_searchable(self):
        data = os.urandom(transfer.CHUNK + 777)
        uid = self.begin(data)["upload_id"]
        self.send(uid, data)
        out = self.finish(uid)
        self.assertEqual(out["saved_as"], "photo from phone.png")
        self.assertEqual(os.path.dirname(out["path"]), os.path.join(os.path.realpath(self.e.files), "KALI Inbox"))
        with open(out["path"], "rb") as f:
            self.assertEqual(f.read(), data)
        self.assertEqual(self.e.indexer.search(query="photo")[0]["rel_path"], "KALI Inbox/photo from phone.png")
        self.assertEqual(os.listdir(os.path.join(self.e.store.dir, "uploads")), [])         # temp data cleaned up

    def test_never_overwrites_anything_names_get_a_counter(self):
        os.makedirs(os.path.join(self.e.files, "KALI Inbox")); self.e.write("KALI Inbox/doc.pdf", b"PRECIOUS ORIGINAL")
        for i, content in enumerate((b"first upload", b"second upload")):
            uid = self.begin(content, "doc.pdf")["upload_id"]; self.send(uid, content)
            self.assertEqual(self.finish(uid)["saved_as"], f"doc ({i + 1}).pdf")
        with open(os.path.join(self.e.files, "KALI Inbox", "doc.pdf"), "rb") as f:
            self.assertEqual(f.read(), b"PRECIOUS ORIGINAL")
        self.assertEqual(self.inbox(), ["doc (1).pdf", "doc (2).pdf", "doc.pdf"])

    def test_wrong_hash_saves_nothing(self):
        data = b"honest bytes"
        with self.phone():
            uid = transfer.upload_begin(self.e.ctx, {"root_id": self.rid, "name": "a.txt", "size": len(data), "sha256": hashlib.sha256(b"other").hexdigest()})["upload_id"]
        self.send(uid, data)
        with self.assertRaises(ToolError) as cm:
            self.finish(uid)
        self.assertEqual(cm.exception.code, "hash_mismatch")
        self.assertEqual(self.inbox(), [])
        self.assertEqual(os.listdir(os.path.join(self.e.store.dir, "uploads")), [])

    def test_incomplete_out_of_order_overflow_and_garbage_chunks(self):
        data = os.urandom(transfer.CHUNK * 2)
        uid = self.begin(data)["upload_id"]
        with self.phone():
            with self.assertRaises(ToolError) as cm:
                transfer.upload_chunk(self.e.ctx, {"upload_id": uid, "index": 1, "data": b64(b"x")})
            self.assertEqual((cm.exception.code, cm.exception.details), ("out_of_order", {"expected": 0}))
            for bad in ("not base64!!", "", b64(b"x" * (transfer.CHUNK + 1))):
                with self.assertRaises(ToolError, msg=bad[:10]):
                    transfer.upload_chunk(self.e.ctx, {"upload_id": uid, "index": 0, "data": bad})
            transfer.upload_chunk(self.e.ctx, {"upload_id": uid, "index": 0, "data": b64(data[:transfer.CHUNK])})
        with self.assertRaises(ToolError) as cm:
            self.finish(uid)
        self.assertEqual(cm.exception.code, "incomplete")
        with self.phone(), self.assertRaises(ToolError) as cm:      # more bytes than declared
            transfer.upload_chunk(self.e.ctx, {"upload_id": uid, "index": 1, "data": b64(data[:transfer.CHUNK] + b"extra")})
        self.assertIn(cm.exception.code, ("bad_size",))

    def test_chunk_larger_than_the_declared_size_is_refused_even_if_small(self):
        uid = self.begin(b"x" * 100)["upload_id"]                         # declared 100 bytes
        with self.phone(), self.assertRaises(ToolError) as cm:
            transfer.upload_chunk(self.e.ctx, {"upload_id": uid, "index": 0, "data": b64(b"y" * 150)})   # 150 bytes: well under CHUNK
        self.assertEqual(cm.exception.code, "bad_size")
        self.assertEqual(self.e.store.one("SELECT received FROM uploads WHERE id=?", (uid,))["received"], 0)
        self.assertEqual(os.path.getsize(os.path.join(self.e.store.dir, "uploads", uid + ".part")), 0)    # nothing was written

    def test_hostile_names_are_sanitised_or_refused(self):
        ok = {"../../../etc/cron.d/evil.txt": "evil.txt", "..\\..\\windows\\system32\\drivers\\etc\\hosts.txt": "hosts.txt", "CON.txt": "_CON.txt",
              'a<b>c:d"e|f?g*.txt': "a_b_c_d_e_f_g_.txt", "  .hidden-ish.pdf  ": "hidden-ish.pdf", "x" * 300 + ".pdf": None, "caf\u00e9 \u65e5\u672c.pdf": "caf\u00e9 \u65e5\u672c.pdf"}
        for raw, expect in ok.items():
            got = transfer.safe_name(raw)
            self.assertTrue(len(got) <= 100 and got.endswith((".txt", ".pdf")))
            if expect:
                self.assertEqual(got, expect, raw)
            self.assertFalse(any(c in got for c in '<>:"/\\|?*'))
        for bad in ("virus.exe", "run.bat", "x.cmd", "s.ps1", "a.vbs", "a.js", "a.msi", "a.lnk", "a.scr", "a.dll", "a.hta", "a.jar", "m.docm", "page.html", "a.svg",
                    "noextension", ".pdf", "", "...", "evil.exe.", "a.PDF.exe"):
            with self.assertRaises(ToolError, msg=bad) as cm:
                transfer.safe_name(bad)
            self.assertTrue(cm.exception.rejected)
        self.assertEqual(transfer.safe_name("invoice.exe.pdf"), "invoice.exe.pdf")      # final extension decides; the file is never executed

    def test_one_phone_cannot_touch_anothers_upload(self):
        data = b"mine"
        uid = self.begin(data, phone=PH1)["upload_id"]
        for fn in (lambda: self.send(uid, data, phone=PH2), lambda: self.finish(uid, phone=PH2)):
            with self.assertRaises(ToolError) as cm:
                fn()
            self.assertEqual(cm.exception.code, "upload_not_found")
        with self.phone(PH2), self.assertRaises(ToolError):
            transfer.upload_cancel(self.e.ctx, {"upload_id": uid})
        self.send(uid, data, phone=PH1); self.assertEqual(self.finish(uid)["size"], 4)

    def test_needs_a_phone_an_approved_root_and_respects_limits(self):
        with self.assertRaises(ToolError) as cm:      # no caller (e.g. PC voice) can never upload
            transfer.upload_begin(self.e.ctx, {"root_id": self.rid, "name": "a.txt", "size": 1, "sha256": "0" * 64})
        self.assertEqual(cm.exception.code, "phone_required")
        with self.assertRaises(ToolError) as cm:
            self.begin(b"x", root=424242)
        self.assertEqual(cm.exception.code, "unknown_root")
        with self.phone(), self.assertRaises(ToolError):
            transfer.upload_begin(self.e.ctx, {"root_id": self.rid, "name": "big.txt", "size": transfer.MAX_TRANSFER + 1, "sha256": "0" * 64})
        self.begin(b"1"); self.begin(b"2")
        with self.assertRaises(ToolError) as cm:
            self.begin(b"3")
        self.assertEqual(cm.exception.code, "too_many_uploads")

    def test_expiry_cancel_and_closed_uploads(self):
        uid = self.begin(b"abc")["upload_id"]
        self.clock.advance(transfer.UPLOAD_TTL_S + 1)
        with self.assertRaises(ToolError) as cm:
            self.send(uid, b"abc")
        self.assertEqual(cm.exception.code, "upload_expired")
        self.assertEqual(os.listdir(os.path.join(self.e.store.dir, "uploads")), [])
        uid = self.begin(b"abc")["upload_id"]
        with self.phone():
            transfer.upload_cancel(self.e.ctx, {"upload_id": uid})
        with self.assertRaises(ToolError) as cm:
            self.send(uid, b"abc")
        self.assertEqual(cm.exception.code, "upload_closed")

    @needs_symlink
    def test_a_symlinked_inbox_cannot_redirect_the_file_outside_the_root(self):
        outside = os.path.join(self.e.tmp, "elsewhere"); os.makedirs(outside)
        os.symlink(outside, os.path.join(self.e.files, "KALI Inbox"))
        data = b"redirect me"
        uid = self.begin(data)["upload_id"]; self.send(uid, data)
        with self.assertRaises(ToolError) as cm:
            self.finish(uid)
        self.assertEqual(cm.exception.code, "inbox_blocked")
        self.assertEqual(os.listdir(outside), [])


class UploadConfirmationTests(ExecBase):
    """Through the real executor: begin needs confirmation showing name/size/destination; chunks only work for the confirmed upload."""

    def setUp(self):
        super().setUp()
        self.rid = self.e.indexer.add_root(self.e.files)

    def test_begin_requires_confirmation_then_the_rest_flows(self):
        from kali_protocol import envelope as env
        data = os.urandom(300_000)
        args = {"root_id": self.rid, "name": "from phone.png", "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        c = self.cmd("files.upload_begin", args)
        q = self.parse(self.ex.handle(c))
        self.assertEqual(q["status"], "confirmation_required")
        s = q["data"]["summary"]
        self.assertEqual((s["name"], s["size"], s["never_overwrites"]), ("from phone.png", 300_000, True))
        self.assertTrue(s["destination"].endswith("KALI Inbox"))
        self.assertEqual(self.e.store.one("SELECT COUNT(*) c FROM uploads")["c"], 0)           # nothing exists until confirmed
        r = self.parse(self.ex.handle_confirm(env.build_confirm(self.phone_kp, "ph_testphone01", "ag_testagent01", c["payload"]["command_id"], q["data"]["confirmation_id"], self.clock())))
        uid = r["data"]["upload_id"]
        for i in range(r["data"]["chunks"]):
            chunk = data[i * transfer.CHUNK:(i + 1) * transfer.CHUNK]
            self.assertEqual(self.run_cmd("files.upload_chunk", {"upload_id": uid, "index": i, "data": b64(chunk)})["status"], "ok")
        done = self.run_cmd("files.upload_finish", {"upload_id": uid})
        self.assertEqual((done["status"], done["data"]["size"]), ("ok", 300_000))
        with open(done["data"]["path"], "rb") as f:
            self.assertEqual(f.read(), data)

    def test_forged_upload_id_does_nothing_and_bad_begin_is_refused_before_asking(self):
        p = self.run_cmd("files.upload_chunk", {"upload_id": "a" * 32, "index": 0, "data": b64(b"x")})
        self.assertEqual((p["status"], p["error"]["code"]), ("rejected", "upload_not_found"))
        c = self.cmd("files.upload_begin", {"root_id": self.rid, "name": "virus.exe", "size": 10, "sha256": "0" * 64})
        p = self.parse(self.ex.handle(c))
        self.assertEqual((p["status"], p["error"]["code"]), ("rejected", "type_not_allowed"))   # never even shown a confirmation


if __name__ == "__main__":
    unittest.main()
