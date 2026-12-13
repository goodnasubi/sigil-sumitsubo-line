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
import textwrap
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUN_KEY = re.compile(r"^(\s*)(?:-\s+)?run:\s*(.*)$")
ENV_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
TEST_FILE = re.compile(r"^test_\w+\.py$")
OPERATORS = ";&|()"


def actual_tests(root):
    return sorted(path.name for path in Path(root).glob("test_*.py"))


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


def fold(block):
    """``>`` の折り畳みブロックを YAML の規則で復号する。

    中身の最小インデントを除き、隣り合う（空でなく、より深くもインデントされていない）行は
    空白1つでつなぐ。空行は改行になる。より深くインデントされた行は改行を保つ。
    """
    indents = [len(line) - len(line.lstrip()) for line in block if line.strip()]
    base = min(indents) if indents else 0
    lines = [line[base:] if line.strip() else "" for line in block]
    out = ""
    previous = None
    blanks = 0
    for line in lines:
        if line == "":
            blanks += 1
            continue
        if previous is None:
            out = line
        else:
            if previous[:1].isspace() or line[:1].isspace():
                separator = "\n" * (blanks + 1)
            elif blanks:
                separator = "\n" * blanks
            else:
                separator = " "
            out += separator + line
        blanks = 0
        previous = line
    return out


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
            # ブロックの親はキー自体（``- run:`` なら ``run`` の桁）。同じ桁以下の行（``shell:`` など）で終わる。
            key_indent = lines[index - 1].index("run:")
            block = []
            while index < len(lines):
                line = lines[index]
                if line.strip() and len(line) - len(line.lstrip()) <= key_indent:
                    break
                block.append(line)
                index += 1
            scripts.append(fold(block) if value.startswith(">") else textwrap.dedent("\n".join(block)))
        else:
            scripts.append(decode_scalar(value))
    return scripts


def commands(script):
    """スクリプト全体を、単純コマンドごとの語の列にする。

    引用符・エスケープの状態は改行をまたいで保つ（引用符の中の改行は区切りではない）。演算子
    （``;`` ``&`` ``|`` ``(`` ``)`` ``<`` ``>`` と引用符の外の改行）だけがコマンドの区切りで、
    ``#`` は引用符の外で語の先頭にあるときだけコメント。here-document は引用符の外の ``<<WORD``
    だけを開始とみなし、本文（終端の行まで）はコマンドとして数えない。引用符は外して語にする。
    """
    script = re.sub(r"\\\n", "", script)
    words, word, in_word, quote = [], [], False, None
    pending = []  # 終端待ちの here-document: (終端語, <<- か)
    expect = None  # ``<<`` の直後: 次の語が終端語（値は <<- か）。リダイレクトの直後は "redirect"
    index = 0
    size = len(script)

    def end_word():
        nonlocal word, in_word, expect
        if not in_word:
            return
        text = "".join(word)
        word, in_word = [], False
        if expect == "redirect":
            expect = None  # リダイレクトの対象。コマンドの語ではない
        elif expect is not None:
            pending.append((text, expect))
            expect = None
        else:
            words.append(text)

    def end_command():
        nonlocal words
        if words:
            found.append(words)
        words = []

    found = []
    while index < size:
        char = script[index]
        index += 1
        if quote == "'":
            if char == "'":
                quote = None
            else:
                word.append(char)
        elif quote == '"':
            if char == '"':
                quote = None
            elif char == "\\" and index < size and script[index] in '"\\$`':
                word.append(script[index])
                index += 1
            else:
                word.append(char)
        elif char == "\\" and index < size:
            word.append(script[index])
            in_word = True
            index += 1
        elif char in "\"'":
            quote = char
            in_word = True
        elif char == "\n":
            end_word()
            end_command()
            while pending:  # here-document の本文を終端の行まで読み飛ばす
                delimiter, dash = pending.pop(0)
                while index < size:
                    end = script.find("\n", index)
                    end = size if end < 0 else end
                    line = script[index:end]
                    index = min(end + 1, size)
                    if (line.lstrip("\t") if dash else line) == delimiter:
                        break
        elif char.isspace():
            end_word()
        elif char == "#" and not in_word:
            while index < size and script[index] != "\n":
                index += 1
        elif char == "<" and script.startswith("<<<", index - 1):
            # here-string（``<<<``）は here-document ではない。リダイレクトとして対象の語を除く。
            end_word()
            index += 2
            expect = "redirect"
        elif char == "<" and script.startswith("<", index):
            end_word()
            index += 1
            dash = script.startswith("-", index)
            index += dash
            expect = dash
        elif char in "<>" or (char == "&" and script.startswith(">", index)):
            # リダイレクトはコマンドを区切らない。直前の fd 番号（``2>``）と対象の語は実行語から除く。
            if in_word and "".join(word).isdigit():
                word, in_word = [], False
            end_word()
            while index < size and script[index] in "<>&|":
                index += 1
            expect = "redirect"
        elif char in OPERATORS:
            end_word()
            end_command()
        else:
            word.append(char)
            in_word = True
    end_word()
    end_command()
    return found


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
