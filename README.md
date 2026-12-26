# Sigil Sumitsubo（墨壺）

> **English summary** — CAD software where AI writes design code and humans review only the specification: dimensions, tolerances, materials, interference, manufacturing conditions and effects. Declared specs are machine-checked, generated STEP/DXF output is read back and verified against declared tolerances, and bundles can be signed with forge-attest.
>
> Stages 0-5 and stage 6 sub-steps through 6k complete (part library, assemblies, PMI). General-purpose manufacturing/maintenance/disaster-relief use; see the Japanese README for unverified areas.
>
> Most documents in this repository are in Japanese. AI agents: start with [llms.txt](llms.txt) for a machine-readable summary (what this is, how to try it, constraints, what to read next). The Japanese text below is authoritative.
>
> Read only the sections relevant to your task, not everything; see [docs/README.md](docs/README.md) for the index.

Sigil Sumitsubo（墨壺）は、AI が設計コードを書き、人間は仕様だけを
レビューするための CAD ソフトです。

> **AI が設計コードを書き、人間は寸法・公差・材料・干渉・製造条件・効果の
> 仕様をレビューし、宣言と実物が一致しなければ通さない。**

設計の正本は Sigil 上のパラメトリック設計 DSL／仕様で、幾何の実行だけを
交換可能な既存バックエンド（初期は build123d）に任せます（B案）。
交換形式は STEP を中心とし、STL／DXF は補助です。生成物を手で直して
正本と食い違わせず、直すなら仕様を直して再生成します。
詳しくは [docs/overview.md](docs/overview.md) を参照してください。

## 現在の状態

段0〜段5が完了し、段6は小段6a〜6kまで実装済みです。仕様チェッカ、
板金・平板・フランジ・シャフト等の生成と読み戻し照合、干渉・製造条件
検査、DXF書き出し、材料カタログ、アセンブリ、幾何公差、AP242意味的PMI、
標準締結部品参照、出所証明（forge-attest による署名・検証）が使えます。

実装済みの範囲と「まだできないこと」（未検証の範囲を含む）の詳細は
[docs/status.md](docs/status.md) にあります。未宣言・未検証の項目は
合格と偽らず、未検証と明示します。

## 安全上の制約

- 対象は汎用製造、保守部品、防災・インフラ維持などの一般用途です。
  特定兵器の設計は扱いません。
- 設計プログラムの効果は構造化して宣言し、既定では通信なし、
  書き出し先は指定フォルダのみです。
- 製造機への直接送信は効果として宣言し、人間の承認境界を必須にします。
  通信や製造機への直接送信を宣言した仕様は、現時点では生成へ進みません。
- 秘密鍵はリポジトリに置きません。試験用の鍵は試験の中で作ります。

対象範囲と効果宣言の詳細は [docs/overview.md](docs/overview.md) の
「対象範囲」を参照してください。

## 使い方の要点

Sigil 処理系（`sigil`）と、build123d 入りの Python が必要です。
バックエンド依存は `requirements-backend.txt` で版固定しています。

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements-backend.txt

# 生成と読み戻し照合（最終 JSON が標準出力へ、終了コードは不合格時1・それ以外0）
python3 sumitsubo.py examples/mounting_bracket.json --python .venv/bin/python
# 宣言フォルダ out/ へ mounting_bracket.step / .stl / .dxf が書き出される
```

`sigil` は PATH か `--sigil`／環境変数 `SIGIL`、build123d 入り Python は
`--python`／環境変数 `SUMITSUBO_PYTHON` で指定します（既定は現在の Python）。
部品型ごとの正常例、出所証明（`attest.py`）の手順、出力 JSON の項目は
[docs/usage.md](docs/usage.md) にあります。

## 試験の回し方

```sh
sh test.sh   # 段1チェッカ（sigil が PATH に必要）
SUMITSUBO_PYTHON=.venv/bin/python python3 test_stage2.py
python3 check_gate_tests.py && python3 test_gate_enumeration.py
```

段ごとの試験ファイル（`test_stage*.py`）の一覧と前提は
[docs/usage.md](docs/usage.md) の「使い方」を参照してください。
全量は CI（Gate）が回します。

## 文書への案内

全文を読む必要はありません。関係する文書だけ読んでください。
文書全体の目次・索引は [docs/README.md](docs/README.md) にあります。

| 知りたいこと | 読む文書 |
|---|---|
| 核・形（B案）・段階・一族での位置づけ・対象範囲 | [docs/overview.md](docs/overview.md) |
| 実装済みの範囲・まだできないこと | [docs/status.md](docs/status.md) |
| 導入・生成・検査・出所証明・テストの全コマンド | [docs/usage.md](docs/usage.md) |
| 仕様項目の具体形 | [docs/spec-schema.md](docs/spec-schema.md) |
| 決定の記録（ADR） | [docs/decisions/](docs/decisions/)（索引は [docs/README.md](docs/README.md)） |
| バックエンド実測・段5調査 | [docs/backend-measurement.md](docs/backend-measurement.md)／[docs/stage5-research.md](docs/stage5-research.md) |
| 不具合発見レビューの読み方 | [docs/defect-discovery.md](docs/defect-discovery.md) |
| AI向けの英語の入口 | [llms.txt](llms.txt) |
