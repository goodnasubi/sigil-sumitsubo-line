"""Gate の試験列挙の完全性を照合する（段6i）。

リポジトリ直下の ``test_*.py`` の実ファイル一覧と、Gate workflow が
``python3 test_*.py`` で実行しているファイルの一覧が一致することを確かめる。
workflow の ``run:`` を YAML のスカラーとして復号し、シェルの語に分けて、コマンドの位置にある
``python3 [オプション] test_*.py`` だけを実行とみなす（コメント・``echo`` の引数・引用符内の文字列は実行でない）。
実ファイルにあるのに Gate に無い（列挙漏れ）、Gate にあるのに実ファイルが無い
（残骸）、同じ試験が複数回列挙されている場合は、理由を出して終了コード1で終わる。
標準ライブラリだけで動き、Gate で毎回最初に実行する。
"""
import argparse
import json
import re
import shlex
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUN_KEY = re.compile(r"^(\s*)(?:-\s+)?run:\s*(.*)$")
ENV_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
TEST_FILE = re.compile(r"^test_\w+\.py$")
OPERATORS = set(";&|()<>")


def actual_tests(root):
    return sorted(path.name for path in Path(root).glob("test_*.py"))


def strip_comment(line):
    """シェルのコメント（引用符の外で、行頭か空白の直後の ``#``）から後ろを捨てる。"""
    quote = None
    for index, char in enumerate(line):
        if quote:
            if char == quote:
                quote = None
        elif char in "\"'":
            quote = char
        elif char == "#" and (index == 0 or line[index - 1].isspace()):
            return line[:index]
    return line


def decode_scalar(value):
    """``run:`` の1行の値を YAML のスカラーとして復号する（平文・単引用符・二重引用符）。"""
    value = value.strip()
    if value[:1] == '"':
        end = 1
        while end < len(value) and value[end] != '"':
            end += 2 if value[end] == "\\" else 1
        body = value[1:end]
        try:
            return json.loads('"' + body + '"')
        except ValueError:
            return body
    if value[:1] == "'":
        end = 1
        while end < len(value):
            if value[end] == "'":
                if value[end + 1:end + 2] == "'":
                    end += 2
                    continue
                break
            end += 1
        return value[1:end].replace("''", "'")
    # 平文のスカラーでは、空白の直後の # から YAML のコメント。
    return re.split(r"\s#", value, maxsplit=1)[0]


def run_scripts(text):
    """workflow から ``run:`` のシェルスクリプトを1つずつ取り出す（行頭のコメントは無視される）。"""
    lines = text.splitlines()
    scripts = []
    index = 0
    while index < len(lines):
        match = RUN_KEY.match(lines[index])
        index += 1
        if not match:
            continue
        value = match.group(2).strip()
        if re.match(r"^[|>][-+0-9]*(\s+#.*)?$", value):
            # ブロックの中身は、``- run:`` ならハイフンの桁、``run:`` ならキーの桁より深くインデントされる。
            key_indent = len(match.group(1))
            block = []
            while index < len(lines):
                line = lines[index]
                if line.strip() and len(line) - len(line.lstrip()) <= key_indent:
                    break
                block.append(line)
                index += 1
            scripts.append("\n".join(block))
        else:
            scripts.append(decode_scalar(value))
    return scripts


def commands(script):
    """スクリプトを、演算子（``&&`` ``||`` ``;`` ``|`` など）で区切った単純コマンドの語の列にする。"""
    joined = re.sub(r"\\\n", " ", script)
    for line in joined.splitlines():
        lexer = shlex.shlex(strip_comment(line), posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        lexer.commenters = ""
        try:
            tokens = list(lexer)
        except ValueError:
            continue
        current = []
        for token in tokens:
            if set(token) <= OPERATORS:
                if current:
                    yield current
                current = []
            else:
                current.append(token)
        if current:
            yield current


def tests_run_by(words):
    """単純コマンドが ``python3 [オプション] test_*.py`` なら、その試験名を返す。"""
    words = list(words)
    while words and ENV_ASSIGNMENT.match(words[0]):
        words.pop(0)
    if not words or Path(words[0]).name not in ("python3", "python"):
        return []
    for word in words[1:]:
        if word.startswith("-"):
            continue
        name = Path(word).name
        return [name] if TEST_FILE.match(name) else []
    return []


def gated_tests(workflow):
    names = []
    for script in run_scripts(Path(workflow).read_text(encoding="utf-8")):
        for words in commands(script):
            names.extend(tests_run_by(words))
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
