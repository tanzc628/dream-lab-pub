"""Run with python -B -m unittest profiler.test_profiler from the repository root."""
import hashlib
import json
from pathlib import Path

import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from profiler import _summary, stage

HERE = Path(__file__).resolve().parent


class TimingTests(unittest.TestCase):
    def test_nested_and_parallel_intervals_and_repeated_stage(self):
        # The overlap [30, 40) belongs to two threads. Count it once.
        calls = [
            dict(name="a", start_ns=10, end_ns=40, exclusive_ns=20),
            dict(name="b", start_ns=15, end_ns=25, exclusive_ns=10),
            dict(name="a", start_ns=30, end_ns=55, exclusive_ns=25),
            dict(name="a", start_ns=70, end_ns=75, exclusive_ns=5),
        ]
        stages = [dict(name="train", start_ns=20, end_ns=50),
                  dict(name="train", start_ns=40, end_ns=73)]
        summary = _summary(100, calls, stages, ["a", "b"])
        self.assertEqual(summary["tool_ns"], 50)
        self.assertEqual(summary["tool_share"], 0.5)
        self.assertEqual(summary["tools"]["a"]["inclusive_ns"], 60)
        self.assertEqual(summary["tools"]["a"]["union_ns"], 50)
        self.assertEqual(summary["stages"]["train"], dict(spans=2, wall_ns=53, tool_ns=38))

    def test_uninstrumented_stage(self):
        with stage("no-op"):
            self.assertEqual(_summary(10, [], [], [])["tool_share"], 0)


class CliTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(dir=HERE.parent)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root / "report.json"
        self.lib = self.root / "camera.py"
        self.script = self.root / "fit.py"

    def launch(self, source, script, *options, expected=0):
        self.lib.write_text(source, encoding="utf-8")
        self.script.write_text(script, encoding="utf-8")
        cmd = [sys.executable, "-B", "-I", str(HERE), "--mode", "creation",
               "--out", self.out.name, *options, self.script.name, "--example-secret"]
        process = subprocess.run(cmd, cwd=self.root, capture_output=True, text=True)
        self.assertEqual(process.returncode, expected, process.stderr)
        raw = self.out.read_text("utf-8")
        self.assertNotIn(self.root.name, raw)
        self.assertNotIn("example-secret", raw)
        return json.loads(raw)

    def test_aliases_nested_calls_args_and_hashes(self):
        report = self.launch(
            "def inner(x): return x + 1\ndef outer(x): return inner(x) * 2",
            "import sys\nfrom profiler import stage\nfrom camera import outer as fit\n"
            "with stage('fit'):\n    assert fit(3) == 8 and sys.argv[1] == '--example-secret'",
            "--tool", "camera:inner,outer", "--tool", "unused:foo")
        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["mode"], "creation")
        self.assertEqual(report["source_sha256"]["camera"],
                         hashlib.sha256(self.lib.read_bytes()).hexdigest())
        self.assertEqual(report["script_sha256"], hashlib.sha256(self.script.read_bytes()).hexdigest())
        self.assertIsNone(report["source_sha256"]["unused"])
        summary = report["summary"]
        self.assertEqual(summary["tools"]["unused.foo"]["calls"], 0)
        self.assertEqual([call["depth"] for call in report["calls"]], [0, 1])
        self.assertEqual(summary["tool_ns"], summary["tools"]["camera.outer"]["inclusive_ns"])
        self.assertEqual(sum(r["exclusive_ns"] for r in report["calls"]), summary["tool_ns"])
        self.assertEqual(summary["stages"]["fit"]["tool_ns"], summary["tool_ns"])

    def test_failure_preserves_return_code_and_records_type_only(self):
        report = self.launch("def f(): raise ValueError('example-secret')",
                             "from camera import f\nf()", "--tool", "camera:f", expected=1)
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["error"], "ValueError")
        self.assertEqual(report["summary"]["tools"]["camera.f"]["errors"], 1)

    def test_unobserved_functions_are_not_assumed_to_run(self):
        report = self.launch("def f(): return 42", "import camera\nraise SystemExit(0)",
                             "--tool", "camera:f")
        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["summary"]["tool_share"], 0.0)
        self.assertIsNotNone(report["source_sha256"]["camera"])

    def test_refuse_overwrite_before_script_runs(self):
        self.out.write_text('{"existing":true}', encoding="utf-8")
        report = self.launch("def f(): pass", "open('unexpected', 'w').close()",
                             "--tool", "camera:f", expected=1)
        self.assertEqual(report, {"existing": True})
        self.assertFalse((self.root / "unexpected").exists())

    def test_two_concurrent_workers(self):
        report = self.launch(
            "from threading import Barrier\nsync = Barrier(2)\ndef f(): sync.wait(timeout=5)",
            "from camera import f\nfrom threading import Thread\n"
            "t = Thread(target=f)\nt.start()\nf()\nt.join()",
            "--tool", "camera:f")
        calls = report["calls"]
        self.assertEqual({e["thread"] for e in calls}, {0, 1})
        self.assertEqual([e["depth"] for e in calls], [0, 0])
        union = max(e["end_ns"] for e in calls) - min(e["start_ns"] for e in calls)
        self.assertEqual(report["summary"]["tool_ns"], union)
        self.assertLessEqual(union, report["summary"]["wall_ns"])



if __name__=="__main__":unittest.main()
