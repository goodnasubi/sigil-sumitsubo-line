"""段6i。Gate の試験列挙の照合（check_gate_tests.py）の試験。"""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import check_gate_tests

HERE = Path(__file__).resolve().parent
WORKFLOW = "      - run: PATH=\"$PWD/x:$PATH\" python3 {name}\n"


class GateEnumeration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.workflow = self.root / "gate.yml"

    def make(self, files, gated, comments=()):
        for name in files:
            (self.root / name).write_text("")
        lines = [f"      # {c}\n" for c in comments]
        lines += [WORKFLOW.format(name=name) for name in gated]
        self.workflow.write_text("jobs:\n" + "".join(lines))

    def run_check(self):
        return subprocess.run(
            [sys.executable, HERE / "check_gate_tests.py", "--root", self.root,
             "--workflow", self.workflow], capture_output=True, text=True)

    def test_matching_passes(self):
        self.make(["test_a.py", "test_b.py"], ["test_a.py", "test_b.py"])
        proc = self.run_check()
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_missing_in_gate_fails(self):
        self.make(["test_a.py", "test_b.py"], ["test_a.py"])
        proc = self.run_check()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("列挙漏れ: test_b.py", proc.stderr)

    def test_stale_gate_entry_fails(self):
        self.make(["test_a.py"], ["test_a.py", "test_gone.py"])
        proc = self.run_check()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("残骸", proc.stderr)
        self.assertIn("test_gone.py", proc.stderr)

    def test_duplicate_fails(self):
        self.make(["test_a.py"], ["test_a.py", "test_a.py"])
        proc = self.run_check()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("重複", proc.stderr)

    def test_comment_is_not_a_run(self):
        self.make(["test_a.py", "test_b.py"], ["test_a.py"], comments=["python3 test_b.py"])
        proc = self.run_check()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("列挙漏れ: test_b.py", proc.stderr)

    def test_trailing_comment_is_not_a_run(self):
        # 行末コメントに退避しても、試験は実行されないので列挙漏れになる。
        self.make(["test_a.py", "test_b.py"], ["test_a.py"])
        with self.workflow.open("a") as handle:
            handle.write("      - run: echo skipped # python3 test_b.py\n")
        proc = self.run_check()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("列挙漏れ: test_b.py", proc.stderr)

    def test_quoted_text_is_not_a_run(self):
        self.make(["test_a.py", "test_b.py"], ["test_a.py"])
        with self.workflow.open("a") as handle:
            handle.write("      - run: echo \"python3 test_b.py\"\n")
            handle.write("      - run: echo 'python3 test_b.py'\n")
        proc = self.run_check()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("列挙漏れ: test_b.py", proc.stderr)

    def test_env_assignments_and_hash_without_space_are_runs(self):
        # 実行行の環境変数代入（引用符つき）は実行を妨げない。空白の直後でない # はコメントでない。
        self.make(["test_a.py"], [])
        self.workflow.write_text(
            'jobs:\n      - run: PATH="$PWD/x:$PATH" FOO=a#b python3 test_a.py # note\n')
        proc = self.run_check()
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_real_repository_is_consistent(self):
        found = check_gate_tests.problems(HERE, HERE / ".github/workflows/gate.yml")
        self.assertEqual(found, [])
        # この試験自身も Gate に列挙されている。
        gated = check_gate_tests.gated_tests(HERE / ".github/workflows/gate.yml")
        self.assertIn("test_gate_enumeration.py", gated)
        self.assertIn("test_stage6h.py", gated)


if __name__ == "__main__":
    unittest.main()
