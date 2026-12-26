# 文書の目次・索引

Sigil Sumitsubo（墨壺）の文書案内です。入口は [../README.md](../README.md)、
AI向けの英語の入口は [../llms.txt](../llms.txt) です。
**全文を読む必要はありません。関係する節だけ読んでください。**

## まず読む文書（README から移転した詳細）

| 文書 | 内容 |
|---|---|
| [overview.md](overview.md) | 核、形（B案）、段階表、Sigil 一族での位置づけ、対象範囲と効果宣言 |
| [status.md](status.md) | 状態（段ごとの実装済みの範囲）、まだできないこと・未検証の範囲 |
| [usage.md](usage.md) | 使い方（導入、生成と読み戻し照合、出所証明、段ごとのテスト、出力 JSON、正常例） |

## 仕様と調査

| 文書 | 内容 |
|---|---|
| [spec-schema.md](spec-schema.md) | 設計仕様スキーマ案（段0）。仕様項目の具体形、段6a〜6k の宣言形式 |
| [backend-measurement.md](backend-measurement.md) | 段2 幾何バックエンド実測（build123d 選定の根拠） |
| [stage5-research.md](stage5-research.md) | 段5 設計調査メモ（部品ライブラリ・アセンブリ・PMI） |
| [defect-discovery.md](defect-discovery.md) | 不具合発見レビューの読み方（正本は sigil 側の写し） |

## 決定の記録（ADR）

| 文書 | 内容 |
|---|---|
| [decisions/0001-sumitsubo-scope-and-spec-schema.md](decisions/0001-sumitsubo-scope-and-spec-schema.md) | ADR 0001: Sumitsubo の範囲と仕様スキーマ |
| [decisions/0002-backend-selection.md](decisions/0002-backend-selection.md) | ADR 0002: 幾何バックエンドの選定と境界 |
| [decisions/0003-stage2-worker-and-boundary.md](decisions/0003-stage2-worker-and-boundary.md) | ADR 0003: 段2ワーカー形態と生成・読み戻し照合の境界 |
| [decisions/0004-stage3-interference-manufacturing-dxf.md](decisions/0004-stage3-interference-manufacturing-dxf.md) | ADR 0004: 段3の干渉・製造条件検査とDXF展開 |
| [decisions/0005-stage4-provenance-manifest.md](decisions/0005-stage4-provenance-manifest.md) | ADR 0005: 段4の出所証明（マニフェストと forge-attest による署名・検証） |
| [decisions/0006-stage5-parts-library-assembly-pmi.md](decisions/0006-stage5-parts-library-assembly-pmi.md) | ADR 0006: 段5の部品ライブラリ・アセンブリ・PMI |
| [decisions/0007-stage6-spacer-channel-fasteners.md](decisions/0007-stage6-spacer-channel-fasteners.md) | ADR 0007: 段6の小段分けと段6a〜6k |

## 作業の種類ごとの読み方

- 仕様を書く・直す: [spec-schema.md](spec-schema.md) の関係する節と、[status.md](status.md) の関係する段。
- 生成・検査を回す: [usage.md](usage.md) の関係するコマンドだけ。
- 実装範囲や未検証範囲を確認する: [status.md](status.md) の「まだできないこと」。
- 方式や境界の理由を確認する: [overview.md](overview.md) と関係する ADR。
- レビューする: [defect-discovery.md](defect-discovery.md) で読み、関係する文書だけ当たる。
