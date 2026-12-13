"""Gate の試験列挙の完全性を照合する（段6i）。

リポジトリ直下の ``test_*.py`` の実ファイル一覧と、Gate workflow が
``python3 test_*.py`` で実行しているファイルの一覧が一致することを確かめる。
実ファイルにあるのに Gate に無い（列挙漏れ）、Gate にあるのに実ファイルが無い
（残骸）、同じ試験が複数回列挙されている場合は、理由を出して終了コード1で終わる。
標準ライブラリだけで動き、Gate で毎回最初に実行する。
"""
import argparse
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUN_PATTERN = re.compile(r"python3\s+(test_\w+\.py)\b")


def actual_tests(root):
    return sorted(path.name for path in Path(root).glob("test_*.py"))


def executable_part(line):
    """行から、行頭・行末の YAML コメントと引用符の中身を除いた、実際に実行される部分を返す。

    ``# ...`` は行頭か空白の直後にあり、引用符の外にあるときだけコメントとみなす。引用符の中の
    文字列（``echo "python3 test_x.py"`` など）は実行される試験ではないので捨てる。
    """
    kept = []
    quote = None
    for index, char in enumerate(line):
        if quote:
            if char == quote:
                quote = None
            continue
        if char in "\"'":
            quote = char
            continue
        if char == "#" and (index == 0 or line[index - 1].isspace()):
            break
        kept.append(char)
    return "".join(kept)


def gated_tests(workflow):
    names = []
    for line in Path(workflow).read_text(encoding="utf-8").splitlines():
        names.extend(RUN_PATTERN.findall(executable_part(line)))
    return names


def problems(root, workflow):
    actual = actual_tests(root)
    gated = gated_tests(workflow)
    found = []
    for name in sorted(set(actual) - set(gated)):
        found.append(f"列挙漏れ: {name} は実ファイルにあるが Gate が実行していない")
    for name in sorted(set(gated) - set(actual)):
        found.append(f"残骸: Gate が {name} を実行するが実ファイルが無い")
    for name in sorted({n for n in gated if gated.count(n) > 1}):
        found.append(f"重複: Gate が {name} を複数回実行している")
    return found


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=HERE)
    parser.add_argument("--workflow", default=HERE / ".github/workflows/gate.yml")
    args = parser.parse_args(argv)
    found = problems(args.root, args.workflow)
    for message in found:
        print(message, file=sys.stderr)
    if found:
        return 1
    print(f"ok: test_*.py {len(actual_tests(args.root))} 件が Gate の列挙と一致")
    return 0


if __name__ == "__main__":
    sys.exit(main())
