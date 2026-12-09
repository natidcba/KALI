import os
import sqlite3
import tempfile
import unittest
from winutil import needs_symlink, posix_only, CAN_SYMLINK

from harness import AgentEnv, make_pdf
from kali_agent import paths as P
from kali_agent.file_index import extractors
from kali_agent.tools import apps, files, system, web
from kali_agent.tools.context import ToolError


class PathGuardTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.root = os.path.join(self.d, "root"); os.makedirs(self.root)
        self.outside = os.path.join(self.d, "outside"); os.makedirs(self.outside)
        for path, text in ((os.path.join(self.outside, "secret.txt"), "s"), (os.path.join(self.root, "ok.txt"), "ok")):
            with open(path, "w") as f:
                f.write(text)

    def test_valid_path_resolves(self):
        self.assertEqual(P.resolve_in_root(self.root, "ok.txt"), os.path.realpath(os.path.join(self.root, "ok.txt")))

    def test_traversal_variants_rejected(self):
        for bad in ["../outside/secret.txt", "a/../../outside/secret.txt", "..\\outside\\secret.txt", "/etc/passwd", "C:\\Windows\\win.ini", "//server/share/x",
                    "", ".", "ok.txt\x00.png", "a/./../../x"]:
            with self.assertRaises(P.PathError, msg=bad):
                P.resolve_in_root(self.root, bad)

    def test_relative_path_validation_layer_on_its_own(self):
        with self.assertRaises(P.PathError) as cm:
            P.validate_relative("a/../b")
        self.assertEqual(cm.exception.code, "path_traversal")
        for bad in ("/abs", "C:\\x", "//unc/share", "", "a\x00b"):
            with self.assertRaises(P.PathError, msg=bad):
                P.validate_relative(bad)
        self.assertEqual(P.validate_relative("a//b/./c.txt"), ["a", "b", "c.txt"])

    @needs_symlink
    def test_symlink_escape_rejected(self):
        os.symlink(self.outside, os.path.join(self.root, "link_dir"))
        os.symlink(os.path.join(self.outside, "secret.txt"), os.path.join(self.root, "link_file.txt"))
        for bad in ["link_dir/secret.txt", "link_file.txt"]:
            with self.assertRaises(P.PathError) as cm:
                P.resolve_in_root(self.root, bad)
            self.assertEqual(cm.exception.code, "outside_approved_root")

    def test_sibling_prefix_is_not_inside(self):
        sib = self.root + "_evil"; os.makedirs(sib)
        self.assertFalse(P.is_within(sib, self.root))

    def test_root_itself_not_a_file_target(self):
        with self.assertRaises(P.PathError):
            P.resolve_in_root(self.root, "sub/..")

    def test_new_root_validation(self):
        sysbad = [os.environ.get("SystemRoot", "C:\\Windows"), os.path.join(os.environ.get("SystemRoot", "C:\\Windows"), "System32")] if os.name == "nt" else ["/etc", "/proc", "/usr/share"]
        for bad in [os.path.abspath(os.sep), *sysbad, os.path.join(self.d, "nope")]:
            with self.assertRaises(P.PathError, msg=bad):
                P.validate_new_root(bad)
        ssh = os.path.join(self.d, ".ssh"); os.makedirs(ssh)
        with self.assertRaises(P.PathError):
            P.validate_new_root(ssh)
        self.assertEqual(P.validate_new_root(self.root), os.path.realpath(self.root))

    def test_credential_file_patterns(self):
        for n in ["id_rsa", "id_rsa.pub", "server.pem", "wallet.kdbx", ".env", ".env.production", "credentials.json", "x.PFX"]:
            self.assertTrue(P.excluded_file_name(n), n)
        self.assertFalse(P.excluded_file_name("chemistry notes.pdf"))


class IndexAndSearchTests(unittest.TestCase):
    def setUp(self):
        self.e = AgentEnv()
        self.rid = self.e.indexer.add_root(self.e.files)

    def tearDown(self):
        self.e.cleanup()

    def scan(self):
        return self.e.indexer.scan_root(self.rid)

    def search(self, **a):
        return files.search(self.e.ctx, a)["results"]

    def test_search_only_inside_approved_roots(self):
        other = os.path.join(self.e.tmp, "unapproved"); os.makedirs(other)
        self.e.write("secret chemistry.txt", "chemistry", root=other)
        self.e.write("chemistry notes.txt", "chemistry reactions")
        self.scan()
        names = [r["name"] for r in self.search(query="chemistry")]
        self.assertEqual(names, ["chemistry notes.txt"])

    def test_disabled_root_not_searchable_or_openable(self):
        self.e.write("a.txt", "needle")
        self.scan()
        fid = self.search(query="needle")[0]["file_id"]
        self.e.indexer.set_root_enabled(self.rid, False)
        self.assertEqual(self.search(query="needle"), [])
        with self.assertRaises(ToolError):
            files.open_file(self.e.ctx, {"file_id": fid})

    def test_default_exclusions_not_indexed(self):
        self.e.write(".ssh/id_rsa", "PRIVATE"); self.e.write(".git/config", "x"); self.e.write("keys/server.pem", "k"); self.e.write(".env", "TOKEN=1")
        self.e.write("AppData/Local/x.txt", "x"); self.e.write(".hidden.txt", "h"); self.e.write("keep.txt", "k")
        if CAN_SYMLINK:
            os.symlink(self.e.files, os.path.join(self.e.files, "loop"))
        self.scan()
        names = sorted(r["name"] for r in self.search(category="text") + self.search(extension="pem") + self.search(extension="env"))
        self.assertEqual(names, ["keep.txt"])
        total = self.e.store.one("SELECT COUNT(*) c FROM files")["c"]
        self.assertEqual(total, 1)

    def test_filename_extension_category_date_and_sort(self):
        self.e.write("old report.txt", "alpha", mtime=1_600_000_000)   # 2020-09-13
        self.e.write("new report.txt", "alpha", mtime=1_700_000_000)   # 2023-11-14
        self.e.write("photo.png", b"\x89PNG\r\n\x1a\n")
        self.scan()
        self.assertEqual([r["name"] for r in self.search(query="report", sort="newest")], ["new report.txt", "old report.txt"])
        self.assertEqual([r["name"] for r in self.search(query="report", sort="oldest")], ["old report.txt", "new report.txt"])
        self.assertEqual([r["name"] for r in self.search(modified_after="2023-01-01", category="text")], ["new report.txt"])
        self.assertEqual([r["name"] for r in self.search(modified_before="2021-01-01")], ["old report.txt"])
        self.assertEqual([r["name"] for r in self.search(extension="PNG")], ["photo.png"])

    def test_results_show_device_path_date_type_size(self):
        self.e.write("a b.txt", "hello")
        self.scan()
        r = self.search(query="hello")[0]
        self.assertEqual(r["path"], os.path.join(os.path.realpath(self.e.files), "a b.txt"))
        for k in ("modified", "extension", "category", "size", "file_id", "root_id"):
            self.assertIn(k, r)
        self.assertEqual(r["size"], 5)

    def test_fts_syntax_cannot_be_injected(self):
        self.e.write("a.txt", "plain words here")
        self.scan()
        for q in ['"', "a OR b", "NEAR(a b)", "col:val", "*", "a AND", "'; DROP TABLE files;--", "{x}", "-a"]:
            self.search(query=q)  # must not raise
        self.assertEqual(self.e.store.one("SELECT COUNT(*) c FROM files")["c"], 1)
        self.assertEqual(self.search(query="   "), [])

    def test_incremental_scan(self):
        self.e.write("a.txt", "one"); self.e.write("b.txt", "two")
        s1 = self.scan(); self.assertEqual((s1["added"], s1["unchanged"]), (2, 0))
        s2 = self.scan(); self.assertEqual((s2["added"], s2["updated"], s2["unchanged"]), (0, 0, 2))
        self.e.write("a.txt", "one changed longer"); os.remove(os.path.join(self.e.files, "b.txt")); self.e.write("c.txt", "three")
        s3 = self.scan(); self.assertEqual((s3["added"], s3["updated"], s3["removed"]), (1, 1, 1))
        self.assertEqual(self.search(query="changed")[0]["name"], "a.txt")
        self.assertEqual(self.search(query="two"), [])  # FTS entry for removed file is gone

    def test_extractors_for_supported_formats(self):
        make_pdf(os.path.join(self.e.files, "lab.pdf"), "Titration of chemistry samples")
        import docx, openpyxl
        from pptx import Presentation
        from PIL import Image
        d = docx.Document(); d.add_paragraph("Organic chemistry syllabus"); d.save(os.path.join(self.e.files, "syl.docx"))
        wb = openpyxl.Workbook(); wb.active["A1"] = "budget quarterly"; wb.save(os.path.join(self.e.files, "b.xlsx"))
        pr = Presentation(); s = pr.slides.add_slide(pr.slide_layouts[5]); s.shapes.title.text = "photosynthesis overview"; pr.save(os.path.join(self.e.files, "p.pptx"))
        Image.new("RGB", (40, 30)).save(os.path.join(self.e.files, "pic.png"))
        self.e.write("n.md", "# markdown heading zebra")
        self.scan()
        for q, name in [("titration", "lab.pdf"), ("syllabus", "syl.docx"), ("quarterly", "b.xlsx"), ("photosynthesis", "p.pptx"), ("zebra", "n.md"), ("40x30", "pic.png")]:
            self.assertEqual([r["name"] for r in self.search(query=q)], [name], q)

    def test_unsupported_and_corrupt_files_are_honest(self):
        self.e.write("scan.pdf", b"%PDF-1.4 not really"); self.e.write("blob.bin", b"\x00\x01\x02" * 50); self.e.write("movie.mp4", b"\x00\x00")
        self.scan()
        by = {r["name"]: r for r in self.search(sort="name")}
        self.assertEqual(by["scan.pdf"]["text_status"], "error")
        self.assertEqual(by["movie.mp4"]["text_status"], "none")
        pv = files.preview(self.e.ctx, {"file_id": by["movie.mp4"]["file_id"]})
        self.assertIn("OCR is not implemented", pv["note"])
        self.assertTrue(pv["untrusted_content"])

    def test_pdf_without_text_layer_reports_none_not_ocr(self):
        path = os.path.join(self.e.files, "scanned.pdf")
        make_pdf(path, "")  # valid PDF, page has no text -> behaves like a scan; OCR is NOT implemented
        self.assertEqual(extractors.extract(path, "pdf", os.path.getsize(path)), ("none", ""))

    def test_open_file_safe_types_only(self):
        self.e.write("doc.pdf", b"%PDF-1.4"); self.e.write("tool.exe", b"MZ"); self.e.write("run.bat", b"echo"); self.e.write("page.svg", b"<svg/>"); self.e.write("m.docm", b"x")
        self.scan()
        ids = {r["name"]: r["file_id"] for r in self.search(sort="name")}
        self.assertEqual(files.open_file(self.e.ctx, {"file_id": ids["doc.pdf"]})["opened"], "doc.pdf")
        self.assertEqual(self.e.opened, [os.path.join(os.path.realpath(self.e.files), "doc.pdf")])
        for name in ("tool.exe", "run.bat", "page.svg", "m.docm"):
            with self.assertRaises(ToolError) as cm:
                files.open_file(self.e.ctx, {"file_id": ids[name]})
            self.assertEqual((cm.exception.code, cm.exception.rejected), ("type_not_openable", True))
        self.assertEqual(len(self.e.opened), 1)

    @needs_symlink
    def test_open_rejects_symlink_swapped_after_indexing(self):
        p = self.e.write("report.pdf", b"%PDF-1.4"); self.scan()
        fid = self.search(query="report")[0]["file_id"]
        outside = os.path.join(self.e.tmp, "outside.pdf")
        with open(outside, "wb") as f:
            f.write(b"%PDF-1.4")
        os.remove(p); os.symlink(outside, p)
        with self.assertRaises(ToolError) as cm:
            files.open_file(self.e.ctx, {"file_id": fid})
        self.assertEqual(cm.exception.code, "outside_approved_root")
        self.assertEqual(self.e.opened, [])

    def test_open_unknown_file_id(self):
        with self.assertRaises(ToolError) as cm:
            files.open_file(self.e.ctx, {"file_id": 99999})
        self.assertEqual(cm.exception.code, "file_not_found")

    def test_list_roots_and_system_status(self):
        r = files.list_roots(self.e.ctx, {})
        self.assertEqual(r["roots"][0]["path"], os.path.realpath(self.e.files))
        s = system.get_status(self.e.ctx, {})
        self.assertTrue(s["hostname"] and s["os"] and s["cpu_count"])
        self.assertIn("memory", s)

    def test_root_cannot_be_blocked_location(self):
        with self.assertRaises(P.PathError):
            self.e.indexer.add_root(os.environ.get("SystemRoot", "C:\\Windows") if os.name == "nt" else "/etc")


class AppAndUrlTests(unittest.TestCase):
    def setUp(self):
        self.e = AgentEnv()
        self.script = self.e.write("prog.sh", "#!/bin/sh\necho started > \"$0.marker\"\n")
        os.chmod(self.script, 0o755)

    def tearDown(self):
        self.e.cleanup()

    @posix_only
    def test_allowlisted_app_launches_with_real_subprocess(self):
        from kali_agent.tools.context import default_launcher
        self.e.ctx.launcher = default_launcher
        apps.add_app(self.e.store, "demo", "Demo App", self.script)
        out = apps.open_application(self.e.ctx, {"app_id": "demo"})
        self.assertEqual(out["started"], "demo")
        import time
        for _ in range(50):
            if os.path.exists(self.script + ".marker"):
                break
            time.sleep(0.1)
        self.assertTrue(os.path.exists(self.script + ".marker"))

    def test_only_allowlisted_ids_launch(self):
        with self.assertRaises(ToolError) as cm:
            apps.open_application(self.e.ctx, {"app_id": "notepad"})
        self.assertEqual((cm.exception.code, cm.exception.rejected), ("app_not_allowlisted", True))
        self.assertEqual(self.e.launched, [])

    def test_shells_and_interpreters_cannot_be_allowlisted(self):
        for name in ("powershell.exe", "cmd.exe", "bash", "python3", "wscript.exe"):
            p = self.e.write("bin/" + name, "x"); os.chmod(p, 0o755)
            with self.assertRaises(ToolError, msg=name) as cm:
                apps.add_app(self.e.store, "bad", "Bad", p)
            self.assertEqual(cm.exception.code, "blocked_program")

    def test_allowlist_input_validation(self):
        for aid, label, path in [("Bad Id", "x", self.script), ("ok", "", self.script), ("ok", "x", "relative/path"), ("ok", "x", "/nonexistent/prog")]:
            with self.assertRaises(ToolError):
                apps.add_app(self.e.store, aid, label, path)

    def test_listing_never_leaks_paths(self):
        apps.add_app(self.e.store, "demo", "Demo App", self.script)
        out = apps.list_applications(self.e.ctx, {})
        self.assertEqual(out["applications"], [{"app_id": "demo", "label": "Demo App"}])

    def test_launch_never_passes_arguments_or_shell(self):
        apps.add_app(self.e.store, "demo", "Demo App", self.script)
        apps.open_application(self.e.ctx, {"app_id": "demo"})
        self.assertEqual(self.e.launched, [os.path.realpath(self.script)])  # exactly one path string, nothing else

    def test_open_url_allows_only_http_https(self):
        self.assertEqual(web.open_url(self.e.ctx, {"url": "https://example.com/a?b=c"})["opened"], "https://example.com/a?b=c")
        for bad in ["file:///etc/passwd", "javascript:alert(1)", "ftp://x.com/a", "data:text/html,hi", "http://user:pw@example.com/", "https://", "https://a.com/a b",
                    "https://a.com:99999/", "calc.exe /c", "http://evil.com@good.com/", "\\\\server\\share"]:
            with self.assertRaises(ToolError, msg=bad):
                web.open_url(self.e.ctx, {"url": bad})
        self.assertEqual(self.e.urls, ["https://example.com/a?b=c"])


if __name__ == "__main__":
    unittest.main()
