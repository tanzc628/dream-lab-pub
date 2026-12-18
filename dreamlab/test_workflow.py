"""Contract tests use temporary files and a one-point fixture. No external actors."""
import io
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock
from contextlib import redirect_stdout
from zipfile import ZipFile

import numpy as np
from PIL import Image

from gsbench import splats
from . import prepare, round, table
from .__main__ import main
from .store import read, write, verify


class WorkflowTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.top = Path(tmp.name).resolve()
        self.w = self.top / "case"
        quiet = redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)
        self.g = np.array([[0, 0, 1, .05, .07, .05, 1, 0, 0, 0, .9, 0, .7, .85]], np.float32)
        self.cam = dict(w=13, h=11, id="private_pose_13", f=14, world_to_camera=np.eye(4).tolist())
        self.review = self.top / "opinion.json"
        write(self.review, dict(opinion="a < b", boxes=[
            dict(alias="A", view="v001", box=[1, 2, 3, 4], note="a & b")]))
        self.reply = self.top / "reply.md"
        self.reply.write_text("Checked.", encoding="utf8")

    def setup_inputs(self, template="lab"):
        prepare.init(self.w, template)
        a = self.w / "input"
        private = self.w / "private"
        (a / "brief.md").write_text("move one point <test>", encoding="utf8")
        splats.write(a / "original.ply", self.g)
        write(private / "cameras.json", [self.cam])
        (private / "targets").mkdir()
        Image.new("RGB", (13, 11)).save(private / "targets/private_pose_13.png")
        (a / "unlisted.txt").write_text("should not escape", encoding="utf8")
        (private / "notes.txt").write_text("hidden-text", encoding="utf8")

    def candidate(self, name, minutes=1):
        out = self.top / name
        (out / "final").mkdir(parents=True)
        splats.write(out / "final/edited.ply", self.g)
        (out / "README.md").write_text("Author-not-public", encoding="utf8")
        (out / "src").mkdir()
        (out / "src/work.py").write_text("raise Exception('never execute this file')", encoding="utf8")
        write(out / "record.json", dict(prepare.FORM, author="mock-author",
              hardware="test-cpu", minutes=minutes))
        return out

    def bind(self, note=None):
        if note is None:
            note = read(self.review)
        note["review_id"] = read(self.w / "blind/seal.json")["review_id"]
        self.review.write_text(json.dumps(note))

    def test_packets_pair_and_review(self):
        self.setup_inputs()
        prepare.check(self.w)
        self.assertFalse((self.w / "pack").exists())
        prepare.prepare(self.w)
        for k in ("solo", "assisted"):
            with ZipFile(self.w / f"pack/packets/{k}.zip") as z:
                allowed = {"original.ply", "record.json", "TASK.md", "splats.py"}
                if k == "assisted":
                    allowed.add("evidence/tools/ops.py")
                self.assertEqual(set(z.namelist()), allowed)
                self.assertNotIn("hidden-text", z.read("TASK.md").decode())
        round.submit(self.w, "solo", self.candidate("a", minutes=31))
        self.assertTrue(read(self.w / "receipts/solo/seal.json")["flags"])
        with self.assertRaises(ValueError):
            round.blind(self.w)
        round.submit(self.w, "assisted", self.candidate("b"))
        round.blind(self.w)
        blind = self.w / "blind/review"
        self.assertEqual({p.name for p in blind.iterdir()}, {"images", "index.html"})
        page = (blind / "index.html").read_text("utf8")
        for word in ["mock-author", "assisted", "test-cpu", "hidden-text", "Author-not-public", "private_pose_13"]:
            self.assertNotIn(word, page)
        self.assertIn("move one point &lt;test&gt;", page)
        self.assertIn(read(self.w / "blind/seal.json")["review_id"], page)
        self.assertEqual(len(list((blind / "images").glob("*.png"))), 3)
        with self.assertRaises(FileExistsError):
            round.blind(self.w)
        self.bind()
        round.reveal(self.w, self.review)
        out = self.w / "reveal"
        self.assertEqual(set(read(out / "metrics.json")["aggregate"]), {"G0", "A", "B"})
        self.assertIn("a &lt; b", (out / "index.html").read_text("utf8"))
        self.assertIn("a &amp; b", (out / "index.html").read_text("utf8"))
        with self.assertRaises(FileExistsError):
            round.reveal(self.w, self.review)
        round.finish(self.w, self.reply)
        self.assertEqual(round.status(self.w), "已结案")
        self.assertEqual(len(read(self.w / "completed/run.json")["participants"]), 2)
        out = self.top / "summary.csv"
        main(["table", str(self.w), "--out", str(out)])
        with out.open(encoding="utf-8-sig") as f:
            entries = list(csv.DictReader(f))
        self.assertEqual([e["group"] for e in entries], ["solo", "assisted"])
        self.assertEqual(entries[0]["control.same_input"], "True")
        self.assertEqual(entries[0]["mae_views"], "1")
        self.assertEqual(entries[0]["minutes"], "31")
        self.assertEqual(entries[0]["cost"], "")
        with self.assertRaises(ValueError):
            table.export([self.w, self.w], self.top / "duplicate.csv")
        with self.assertRaises(FileExistsError):
            table.export([self.w], out)
        self.reply.write_text("changed")
        self.assertEqual((self.w / "completed/reflection.md").read_text("utf8").strip(), "Checked.")
        (self.w / "reveal/metrics.json").write_text("{}", encoding="utf8")
        with self.assertRaises(ValueError):
            round.status(self.w)

    def test_real_with_no_references(self):
        self.setup_inputs("real")
        prepare.prepare(self.w)
        self.assertFalse((self.w / "pack/host/targets").exists())
        round.submit(self.w, "editor", self.candidate("a"))
        round.blind(self.w)
        self.bind()
        round.reveal(self.w, self.review)
        scores = read(self.w / "reveal/metrics.json")
        self.assertEqual(scores["mode"], "visual")
        self.assertEqual(scores["aggregate"], {})
        self.assertEqual(scores["views"][0]["values"], {})
        round.finish(self.w, self.reply)
        self.assertIsNone(list(table.records([self.w]))[0]["mae"])
        self.assertEqual(round.status(self.w), "已结案")

    def test_cli_tutorial_using_minimal_stub_assets(self):
        def minimal(folder):
            folder.mkdir()
            for n in ("original", "candidate", "edited"):
                splats.write(folder / f"{n}.ply", self.g)
            write(folder / "cameras.json", [self.cam])
            for k, fmt in [("targets", "RGB"), ("masks", "L")]:
                (folder / k).mkdir()
                Image.new(fmt, (13, 11)).save(folder / k / "private_pose_13.png")
        p = str(self.w)
        with mock.patch("gsbench.demo.demo", side_effect=minimal):
            main(["init", p, "--template", "balloon"])
        for cmd in ["check", "prepare"]:
            main([cmd, p])
        main(["submit", p, "solo", p + "/example-return"])
        main(["blind", p])
        main(["reveal", p, p + "/blind/example-review.json"])
        main(["finish", p, p + "/example-reflection.md"])
        main(["status", p])
        results = read(self.w / "completed/run.json")["results"]
        self.assertEqual(results["aggregate"]["A"]["inside"], dict(n=0, mean=None))
        self.assertIn("post", results["names"])

    def test_skip_overwrite_and_independent_copies(self):
        self.setup_inputs()
        prepare.prepare(self.w)
        with self.assertRaises(FileExistsError):
            prepare.prepare(self.w)
        submission = self.candidate("one")
        round.submit(self.w, "solo", submission)
        with self.assertRaises(FileExistsError):
            round.submit(self.w, "solo", submission)
        (submission / "final/edited.ply").write_bytes(b"bad")
        round.skip(self.w, "assisted", "timeout")
        round.blind(self.w)
        self.assertEqual(read(self.w / "blind/key.json"), {"A": "solo"})
        self.bind()
        round.reveal(self.w, self.review)
        round.finish(self.w, self.reply)
        missing = list(table.records([self.w]))[1]
        self.assertEqual(missing["reason"], "timeout")
        self.assertIsNone(missing["points"])
        with self.assertRaises(ValueError):
            round.skip(self.w, "solo", "too late")

    def test_escape_and_duplicate_group_rejected(self):
        self.setup_inputs()
        p = self.w / "plan.toml"
        orig = p.read_text("utf8")
        for bad in ['../private/notes.txt', 'D:/outside/file.txt', 'tools/../../private', '/x', 'a//b',
                    'x:y', '.private/a', 'aux.txt']:
            p.write_text(orig.replace("tools/ops.py", bad), encoding="utf8")
            with self.assertRaises(ValueError, msg=bad):
                prepare.prepare(self.w)
        for old, new in [('id = "assisted"', 'id = "solo"'), ("minutes", "minutess")]:
            p.write_text(orig.replace(old, new), encoding="utf8")
            with self.assertRaises(ValueError):
                prepare.prepare(self.w)
        self.assertFalse((self.w / "pack").exists())

    def test_lock_and_format(self):
        self.setup_inputs()
        target = self.w / "private/targets/private_pose_13.png"
        Image.new("RGB", (1, 1)).save(target)
        with self.assertRaises(ValueError):
            prepare.prepare(self.w)
        Image.new("RGB", (13, 11)).save(target)
        prepare.prepare(self.w)
        with (self.w / "plan.toml").open("a") as f:
            f.write("\n# changed")
        with self.assertRaises(ValueError):
            round.status(self.w)
        (self.w / "pack/host/cameras.json").write_text("[]")
        with self.assertRaises(ValueError):
            verify(self.w / "pack")

    def test_invalid_review_retains_blind_and_allows_retry(self):
        self.setup_inputs("real")
        prepare.prepare(self.w)
        round.submit(self.w, "editor", self.candidate("a"))
        round.blind(self.w)
        for xywh in ([1, 1, 13, 2], [1, -1, 5, 7], [0, 0, 0, 0], [True, 1, 1, 1]):
            self.bind(dict(opinion="ok", boxes=[
                dict(alias="A", view="v001", box=xywh, note="check")]))
            with self.assertRaises(ValueError):
                round.reveal(self.w, self.review)
        self.review.write_text(json.dumps(dict(review_id="another", opinion="ok", boxes=[])))
        with self.assertRaisesRegex(ValueError, "另一轮"):
            round.reveal(self.w, self.review)
        self.bind(dict(opinion="ok", boxes=[dict(alias=" A ", view="v001", box=[1,2,3,4], note="a")]))
        with self.assertRaises(ValueError):
            round.reveal(self.w, self.review)
        self.assertFalse((self.w / "reveal").exists())
        self.assertTrue((self.w / "blind").exists())
        self.bind(dict(opinion="OK", boxes=[]))
        round.reveal(self.w, self.review)
        (self.w / "blind").rename(self.top / "backup")
        with self.assertRaisesRegex(ValueError, "前置"):
            round.status(self.w)

    def test_invalid_submission_preserves_slot(self):
        self.setup_inputs("real")
        prepare.prepare(self.w)
        p = self.candidate("a")
        (p / "record.json").write_text("{}")
        with self.assertRaises(ValueError):
            round.submit(self.w, "editor", p)
        self.assertFalse((self.w / "receipts/editor").exists())
        (p / "final/edited.ply").write_bytes(b"not a model")
        with self.assertRaises(ValueError):
            round.submit(self.w, "editor", p)
        self.assertFalse((self.w / "receipts/editor").exists())

    def test_failed_render_and_incomplete_receipt(self):
        self.setup_inputs("real")
        prepare.prepare(self.w)
        p = self.candidate("a")
        with mock.patch.object(splats, "render", side_effect=ValueError("bad projection")):
            with self.assertRaisesRegex(ValueError, "bad projection"):
                round.submit(self.w, "editor", p)
        self.assertFalse((self.w / "receipts/editor").exists())
        round.submit(self.w, "editor", p)
        (self.w / "receipts/editor/seal.json").rename(self.top / "backup.json")
        with self.assertRaisesRegex(ValueError, "收据不完整"):
            round.status(self.w)

    def test_safe_table_and_record_format(self):
        self.assertEqual(table._safe("  =A1"), "'  =A1")
        self.assertEqual(table._safe(0), 0)
        for overrides in ({"minutes": -1}, {"gpu_minutes": True}, {"cost": 12},
                          {"used_tools": "one"}, {"minutes": float("nan")}):
            with self.assertRaises(ValueError):
                round._record(dict(prepare.FORM, author="editor", hardware="CPU", **overrides))

    def test_text_allowlist(self):
        self.setup_inputs("real")
        prepare.prepare(self.w)
        p = self.candidate("a")
        (p / "src/cache.bin").write_bytes(b"cache")
        with self.assertRaisesRegex(ValueError, "src/"):
            round.submit(self.w, "editor", p)
        self.assertFalse((self.w / "receipts/editor").exists())
