import json
import os
import unittest
from winutil import needs_symlink, posix_only, CAN_SYMLINK
from unittest import mock

from harness import AgentEnv, Clock
from kali_agent.tools import organize
from kali_agent.tools.context import ToolError

DAY = 86400
T_2023_11 = 1_700_000_000  # 2023-11-14 UTC
T_2021_03 = 1_615_000_000  # 2021-03-06 UTC


def tree(base):
    out = {}
    for d, _, fs in os.walk(base):
        for f in fs:
            p = os.path.join(d, f)
            with open(p, "rb") as fh:
                out[os.path.relpath(p, base).replace(os.sep, "/")] = fh.read()
    return out


class OrganizeBase(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.e = AgentEnv(self.clock)
        self.rid = self.e.indexer.add_root(self.e.files)
        self.e.write("report.pdf", "PDF-A", mtime=T_2023_11)
        self.e.write("notes.txt", "TXT-A", mtime=T_2021_03)
        self.e.write("photo.jpg", "JPG-A", mtime=T_2023_11)
        self.e.write("data.xlsx", "XLS-A", mtime=T_2021_03)
        self.e.write("weird.xyz", "OTHER", mtime=T_2023_11)
        self.e.write(".hidden", "h")
        self.e.write("existing_dir/keep.txt", "keep")
        self.before = tree(self.e.files)

    def tearDown(self):
        self.e.cleanup()

    def plan(self, scheme="by_type"):
        return organize.plan(self.e.ctx, {"root_id": self.rid, "scheme": scheme})

    def apply(self, plan_id):
        return organize.apply(self.e.ctx, {"plan_id": plan_id})


class PlanTests(OrganizeBase):
    def test_hidden_and_credential_files_are_never_proposed(self):
        self.e.write("id_rsa", "KEY"); self.e.write("server.pem", "K")
        srcs = {m["src_rel"] for m in self.plan()["moves"]}
        self.assertFalse(srcs & {".hidden", "existing_dir", "id_rsa", "server.pem"})

    def test_plan_is_dry_run_and_accurate(self):
        p = self.plan("by_type")
        self.assertEqual(tree(self.e.files), self.before)  # nothing moved
        got = {m["src_rel"]: m["dst_rel"] for m in p["moves"]}
        self.assertEqual(got, {"report.pdf": "PDFs/report.pdf", "notes.txt": "Text/notes.txt", "photo.jpg": "Images/photo.jpg",
                               "data.xlsx": "Spreadsheets/data.xlsx", "weird.xyz": "Other/weird.xyz"})
        self.assertTrue(p["dry_run"] and p["can_apply"])
        self.assertTrue(all(m["reason"] for m in p["moves"]))

    def test_date_schemes(self):
        self.assertEqual({m["src_rel"]: m["dst_rel"] for m in self.plan("by_date")["moves"]}["notes.txt"], "2021-03/notes.txt")
        self.assertEqual({m["src_rel"]: m["dst_rel"] for m in self.plan("by_type_and_date")["moves"]}["report.pdf"], "PDFs/2023-11/report.pdf")

    @needs_symlink
    def test_hidden_dirs_links_and_credentials_are_never_proposed(self):
        os.symlink(os.path.join(self.e.files, "report.pdf"), os.path.join(self.e.files, "alias.pdf"))
        self.e.write("id_rsa", "KEY"); self.e.write("server.pem", "K")
        srcs = {m["src_rel"] for m in self.plan()["moves"]}
        self.assertFalse(srcs & {".hidden", "existing_dir", "alias.pdf", "id_rsa", "server.pem"})

    def test_unapproved_root_rejected(self):
        with self.assertRaises(ToolError) as cm:
            organize.plan(self.e.ctx, {"root_id": 999, "scheme": "by_type"})
        self.assertEqual((cm.exception.code, cm.exception.rejected), ("unknown_root", True))

    def test_collision_detected_at_plan_time(self):
        self.e.write("PDFs/report.pdf", "ALREADY HERE")
        p = self.plan()
        self.assertFalse(p["can_apply"])
        self.assertEqual([(c["src_rel"], c["problem"]) for c in p["collisions"]], [("report.pdf", "destination_exists")])
        with self.assertRaises(ToolError) as cm:
            organize.summarize_apply(self.e.ctx, {"plan_id": p["plan_id"]})
        self.assertEqual(cm.exception.code, "collision")
        with self.assertRaises(ToolError):
            self.apply(p["plan_id"])
        self.assertEqual(tree(self.e.files)["PDFs/report.pdf"], b"ALREADY HERE")

    def test_destination_folder_that_is_a_file_is_a_collision(self):
        self.e.write("Images", "I am a file, not a folder")
        p = self.plan()
        self.assertIn("photo.jpg", [c["src_rel"] for c in p["collisions"]])
        self.assertFalse(p["can_apply"])


class ApplyUndoTests(OrganizeBase):
    def test_apply_moves_files_and_undo_restores_everything(self):
        pid = self.plan()["plan_id"]
        res = self.apply(pid)
        self.assertEqual((res["status"], res["moved"], res["failed"]), ("completed", 5, []))
        after = tree(self.e.files)
        self.assertEqual(after["PDFs/report.pdf"], b"PDF-A")
        self.assertNotIn("report.pdf", after)
        self.assertEqual(after["existing_dir/keep.txt"], b"keep")
        self.assertEqual(sorted(after.values()), sorted(self.before.values()))  # same contents: nothing deleted, nothing lost
        und = organize.undo(self.e.ctx, {"operation_id": res["operation_id"]})
        self.assertEqual((und["status"], und["restored"], und["problems"]), ("undone", 5, []))
        self.assertEqual(tree(self.e.files), self.before)
        for d in ("PDFs", "Text", "Images", "Spreadsheets", "Other"):
            self.assertFalse(os.path.exists(os.path.join(self.e.files, d)), d)  # dirs we created are removed again
        self.assertTrue(os.path.isdir(os.path.join(self.e.files, "existing_dir")))

    def test_index_follows_moves(self):
        res = self.apply(self.plan()["plan_id"])
        hit = self.e.indexer.search(query="report")
        self.assertEqual(hit[0]["rel_path"], "PDFs/report.pdf")
        organize.undo(self.e.ctx, {"operation_id": res["operation_id"]})
        self.assertEqual(self.e.indexer.search(query="report")[0]["rel_path"], "report.pdf")

    def test_plan_is_single_use(self):
        pid = self.plan()["plan_id"]
        self.apply(pid)
        with self.assertRaises(ToolError) as cm:
            self.apply(pid)
        self.assertEqual(cm.exception.code, "plan_already_applied")

    def test_plan_expires(self):
        pid = self.plan()["plan_id"]
        self.clock.advance(organize.PLAN_TTL_S + 1)
        with self.assertRaises(ToolError) as cm:
            self.apply(pid)
        self.assertEqual(cm.exception.code, "plan_expired")
        self.assertEqual(tree(self.e.files), self.before)

    def test_collision_appearing_after_preview_aborts_with_zero_changes(self):
        pid = self.plan()["plan_id"]
        self.e.write("Images/photo.jpg", "SOMEONE ELSE'S FILE")  # created between preview and apply
        with self.assertRaises(ToolError) as cm:
            self.apply(pid)
        self.assertEqual(cm.exception.code, "preflight_failed")
        self.assertIn("destination_exists", json.dumps(cm.exception.details))
        now = tree(self.e.files)
        self.assertEqual(now["Images/photo.jpg"], b"SOMEONE ELSE'S FILE")
        self.assertEqual({k: v for k, v in now.items() if k != "Images/photo.jpg"}, self.before)

    def test_source_changed_after_preview_aborts(self):
        pid = self.plan()["plan_id"]
        self.e.write("notes.txt", "EDITED AFTER PREVIEW, different size")
        with self.assertRaises(ToolError) as cm:
            self.apply(pid)
        self.assertIn("source_changed_since_preview", json.dumps(cm.exception.details))
        self.assertNotIn("Text/notes.txt", tree(self.e.files))

    @needs_symlink
    def test_source_replaced_by_symlink_aborts(self):
        pid = self.plan()["plan_id"]
        outside = os.path.join(self.e.tmp, "outside.txt")
        with open(outside, "w") as f:
            f.write("outside")
        os.remove(os.path.join(self.e.files, "notes.txt")); os.symlink(outside, os.path.join(self.e.files, "notes.txt"))
        with self.assertRaises(ToolError):
            self.apply(pid)
        self.assertTrue(os.path.exists(outside))

    def test_never_overwrites_even_if_destination_appears_mid_operation(self):
        pid = self.plan()["plan_id"]
        real_move = organize.safe_move
        calls = {"n": 0}

        def racing_move(src, dst):
            calls["n"] += 1
            if calls["n"] == 2:  # someone creates the destination right before the 2nd move
                with open(dst, "w") as f:
                    f.write("RACER")
            return real_move(src, dst)

        with mock.patch.object(organize, "safe_move", racing_move):
            res = self.apply(pid)
        self.assertEqual(res["status"], "partial")
        self.assertEqual(res["moved"], 1)
        self.assertEqual(len(res["failed"]), 1)
        self.assertEqual(res["failed"][0]["error"], "FileExistsError")
        self.assertEqual(res["not_attempted"], 3)
        self.assertIn(b"RACER", tree(self.e.files).values())  # never overwritten
        self.assertEqual(sum(1 for v in tree(self.e.files).values() if v == b"RACER"), 1)
        self.assertEqual(sorted(v for v in tree(self.e.files).values() if v != b"RACER"), sorted(self.before.values()))  # no file lost
        und = organize.undo(self.e.ctx, {"operation_id": res["operation_id"]})  # completed part is reversible
        self.assertEqual(und["restored"], 1)

    def test_undo_never_overwrites_a_file_that_took_the_original_place(self):
        res = self.apply(self.plan()["plan_id"])
        self.e.write("report.pdf", "NEW FILE WITH ORIGINAL NAME")
        und = organize.undo(self.e.ctx, {"operation_id": res["operation_id"]})
        self.assertEqual(und["status"], "partially_undone")
        self.assertEqual([p["problem"] for p in und["problems"]], ["original_location_occupied"])
        t = tree(self.e.files)
        self.assertEqual(t["report.pdf"], b"NEW FILE WITH ORIGINAL NAME")
        self.assertEqual(t["PDFs/report.pdf"], b"PDF-A")  # moved file kept safely

    def test_undo_reports_missing_files_and_keeps_going(self):
        res = self.apply(self.plan()["plan_id"])
        os.remove(os.path.join(self.e.files, "Images", "photo.jpg"))
        und = organize.undo(self.e.ctx, {"operation_id": res["operation_id"]})
        self.assertEqual(und["restored"], 4)
        self.assertEqual([p["problem"] for p in und["problems"]], ["moved_file_missing"])

    def test_undo_twice_is_refused(self):
        res = self.apply(self.plan()["plan_id"])
        organize.undo(self.e.ctx, {"operation_id": res["operation_id"]})
        with self.assertRaises(ToolError) as cm:
            organize.undo(self.e.ctx, {"operation_id": res["operation_id"]})
        self.assertEqual(cm.exception.code, "not_undoable")

    def test_apply_refused_when_root_no_longer_approved(self):
        pid = self.plan()["plan_id"]
        self.e.indexer.set_root_enabled(self.rid, False)
        with self.assertRaises(ToolError) as cm:
            self.apply(pid)
        self.assertEqual(cm.exception.code, "unknown_root")
        self.assertEqual(tree(self.e.files), self.before)

    def test_manifest_is_persisted_before_and_during_moves(self):
        pid = self.plan()["plan_id"]
        seen = []
        real = organize.safe_move

        def spy(src, dst):
            row = self.e.store.one("SELECT status, manifest FROM org_operations")
            seen.append((row["status"], sum(1 for x in json.loads(row["manifest"])["entries"] if x["status"] == "done")))
            return real(src, dst)

        with mock.patch.object(organize, "safe_move", spy):
            self.apply(pid)
        self.assertTrue(all(s == "in_progress" for s, _ in seen))
        self.assertEqual([d for _, d in seen], [0, 1, 2, 3, 4])  # write-ahead record updated after each move

    def test_safe_move_refuses_existing_destination(self):
        a, b = self.e.write("a.txt", "A"), self.e.write("b.txt", "B")
        with self.assertRaises(FileExistsError):
            organize.safe_move(a, b)
        self.assertEqual((open(a).read(), open(b).read()), ("A", "B"))


if __name__ == "__main__":
    unittest.main()
