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

    def write_runs(self, files, *run_lines):
        for name in files:
            (self.root / name).write_text("")
        self.workflow.write_text("jobs:\n  steps:\n" + "".join(run_lines))

    def test_command_argument_is_not_a_run(self):
        # echo の引数にしただけでは試験は実行されない。
        self.write_runs(["test_a.py"], "      - run: echo python3 test_a.py\n")
        proc = self.run_check()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("列挙漏れ: test_a.py", proc.stderr)
        self.write_runs(["test_a.py"], "      - run: printf '%s' python3 test_a.py | cat\n")
        self.assertEqual(self.run_check().returncode, 1)

    def test_yaml_quoted_run_value_is_decoded(self):
        # run の値全体をYAMLの引用符で囲んでも、中身が実行されるなら列挙として数える。
        self.write_runs(
            ["test_a.py", "test_b.py", "test_c.py"],
            r'      - run: "PATH=\"$PWD/x:$PATH\" SIGIL=\"$PWD/y\" python3 test_a.py"' + "\n",
            "      - run: 'PATH=\"$PWD/x\" python3 test_b.py'\n",
            "      - run: 'echo ''it'' && python3 test_c.py'\n")
        proc = self.run_check()
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_command_position_and_chains(self):
        self.write_runs(
            ["test_a.py", "test_b.py", "test_c.py", "test_d.py"],
            "      - run: cd sub && FOO=1 python3 -u test_a.py\n",
            "      - run: true || python3 ./test_b.py; echo done\n",
            "      - run: |\n          set -e\n          # python3 test_d.py\n"
            "          python3 test_c.py \\\n            --flag\n",
            "      - name: python3 test_d.py\n        run: echo no\n")
        proc = self.run_check()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("列挙漏れ: test_d.py", proc.stderr)
        for name in ("test_a.py", "test_b.py", "test_c.py"):
            self.assertNotIn(name, proc.stderr)

    def test_quoted_operator_is_not_a_separator(self):
        # 引用符・エスケープの中の ; や && はコマンドの区切りではなく、echo の引数のまま。
        for line in ("echo ';' python3 test_a.py", 'echo "&&" python3 test_a.py',
                     "echo a\\; python3 test_a.py", "echo '|' python3 test_a.py"):
            with self.subTest(line=line):
                self.write_runs(["test_a.py"], f"      - run: {line}\n")
                proc = self.run_check()
                self.assertEqual(proc.returncode, 1, line)
                self.assertIn("列挙漏れ: test_a.py", proc.stderr)
        self.write_runs(["test_a.py"], "      - run: echo ';' && python3 test_a.py\n")
        self.assertEqual(self.run_check().returncode, 0)

    def test_folded_block_is_joined_by_yaml_rules(self):
        # run: > は改行を空白に折り畳むので、2行に分けても1つのコマンド（echo の引数）になる。
        self.write_runs(
            ["test_a.py", "test_b.py"],
            "      - run: >\n          echo skipped\n          python3 test_a.py\n",
            "      - run: |\n          echo skipped\n          python3 test_b.py\n")
        proc = self.run_check()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("列挙漏れ: test_a.py", proc.stderr)
        self.assertNotIn("test_b.py", proc.stderr)
        # 空行を挟めば別のコマンドになる。
        (self.root / "test_b.py").unlink()
        self.write_runs(
            ["test_a.py"],
            "      - run: >\n          echo skipped\n\n          python3 test_a.py\n")
        self.assertEqual(self.run_check().returncode, 0)

    def test_folded_block_ends_at_run_key_depth(self):
        # 同じステップの後続キー（shell:）をブロック本文に取り込まない。
        self.write_runs(
            ["test_a.py"],
            "      - run: >\n          echo skipped\n          python3 test_a.py\n"
            "        shell: bash\n")
        proc = self.run_check()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("列挙漏れ: test_a.py", proc.stderr)
        self.write_runs(
            ["test_a.py"],
            "      - run: |\n          python3 test_a.py\n        shell: bash\n")
        self.assertEqual(self.run_check().returncode, 0)

    def test_heredoc_body_is_not_a_command(self):
        for opener in ("cat <<'EOF'", "cat <<EOF", 'cat <<"EOF"'):
            with self.subTest(opener=opener):
                self.write_runs(
                    ["test_a.py"],
                    f"      - run: |\n          {opener}\n          python3 test_a.py\n          EOF\n")
                proc = self.run_check()
                self.assertEqual(proc.returncode, 1)
                self.assertIn("列挙漏れ: test_a.py", proc.stderr)
        # 終端の後ろのコマンドは数える。
        self.write_runs(
            ["test_a.py"],
            "      - run: |\n          cat <<EOF\n          x\n          EOF\n          python3 test_a.py\n")
        self.assertEqual(self.run_check().returncode, 0)

    def test_quote_state_spans_lines(self):
        # 引用符の中の改行はコマンドの区切りではない（echo の引数が複数行にまたがるだけ）。
        self.write_runs(
            ["test_a.py"],
            "      - run: |\n          echo \"skipped\n          python3 test_a.py\n          \"\n")
        proc = self.run_check()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("列挙漏れ: test_a.py", proc.stderr)
        self.write_runs(
            ["test_a.py"],
            "      - run: |\n          echo 'x\n          y'\n          python3 test_a.py\n")
        self.assertEqual(self.run_check().returncode, 0)

    def test_quoted_or_commented_heredoc_marker_is_not_a_heredoc(self):
        # 引用符・コメント内の << は here-document の開始ではない。後続の実行行は数える。
        for first in ("echo '<<EOF'", 'echo "<<EOF"', "echo hi # <<EOF", "echo a\\<<EOF"):
            with self.subTest(first=first):
                self.write_runs(
                    ["test_a.py"],
                    f"      - run: |\n          {first}\n          python3 test_a.py\n")
                proc = self.run_check()
                self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_here_string_is_not_a_heredoc(self):
        self.write_runs(
            ["test_a.py"],
            "      - run: |\n          cat <<< \"setup\"\n          python3 test_a.py\n")
        proc = self.run_check()
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_dash_heredoc_strips_only_tabs(self):
        # <<- が除くのは行頭のタブだけ。スペース付きの EOF は終端ではなく本文のまま。
        self.write_runs(
            ["test_a.py"],
            "      - run: |\n          cat <<-EOF\n           EOF\n          python3 test_a.py\n          EOF\n")
        proc = self.run_check()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("列挙漏れ: test_a.py", proc.stderr)
        # タブ付きの終端は終端として扱う。
        self.write_runs(
            ["test_a.py"],
            "      - run: |\n          cat <<-EOF\n          \tEOF\n          python3 test_a.py\n")
        self.assertEqual(self.run_check().returncode, 0)

    def test_redirection_does_not_split_command(self):
        # リダイレクトの対象は実行語ではない: ``echo > python3 test_a.py`` は試験を実行しない。
        self.write_runs(["test_a.py"], "      - run: echo > python3 test_a.py\n")
        proc = self.run_check()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("列挙漏れ: test_a.py", proc.stderr)
        # 実行する正しい形（リダイレクトが途中に入る）は数える。
        for line in ("python3 > /dev/null test_a.py", "python3 test_a.py > out.log 2>&1",
                     "python3 test_a.py 2>/dev/null", "python3 test_a.py &> out.log",
                     "python3 test_a.py < /dev/null"):
            with self.subTest(line=line):
                self.write_runs(["test_a.py"], f"      - run: {line}\n")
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
