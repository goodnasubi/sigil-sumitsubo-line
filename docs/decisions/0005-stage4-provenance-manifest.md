# ADR 0005: 段4の出所証明（マニフェストと forge-attest による署名・検証）

- 日付: 2026-12-13
- 状態: 採用（段4）。マニフェストの作成・署名・検証が CLI（`attest.py`）で回り、
  正常系・生成物の1バイト改変・仕様や検査結果の変更・マニフェスト改ざんを
  テスト（`test_stage4.py`）で確認できる。Atelier 側の表示は
  goodnasubi/sigil-atelier-desk に置く（入力形式は本 ADR 決定5）。
- 背景: ADR 0001 決定8の段4は、仕様・パラメータ・バックエンド版・検査結果・
  生成物ハッシュのマニフェストを forge-attest で署名・検証し、生成物を
  1バイトでも変えると検証が落ちることを求める。決定6は依存一覧と版を
  マニフェストに含めることを求める。バイト列の完全再現性は主張しない。
- 対象範囲: 汎用製造、保守部品、防災・インフラ維持などの一般用途。
  特定兵器の設計は扱わない。

## 決定

### 決定 1: 署名の対象はマニフェスト1ファイルとする

forge-attest（goodnasubi/sigil-forge-attest、ADR 0076）の成果物として
署名するのは、マニフェスト（正規化 JSON）1ファイルである。マニフェストには
仕様・検査結果・生成物の SHA-256 を記載し、検証時に手元のファイルを
再計算して照合する。生成物ごとに証明を作らない理由は、(1) 「この仕様から
この検査を経てこの3ファイルが生まれた」という束ね自体が証明の中身であり、
ファイル別の証明では束ねが署名で守られない、(2) forge-attest の依存表
（ロック表・許可表）は「依存の取得元」を守る仕組みで、同じ実行の生成物同士の
関係を表すものではない、の2点である。

署名・検証の実装は forge-attest の CLI をそのまま使う。墨壺は署名方式・
鍵の形式・信頼束・失効一覧・時刻の扱いを再実装しない。`attest.py` は
秘密鍵を読まず、パスを forge-attest へ渡すだけである。成果物の種別
（`artifact_kind`）は `sumitsubo-manifest`、名前は `<部品名>.manifest`、
版は仕様の `version` とする。

### 決定 2: マニフェストの中身（`sumitsubo-manifest-v1`）

| キー | 中身 |
|---|---|
| `schema` | `sumitsubo-manifest-v1` |
| `part` | 仕様の `name`・`version` |
| `spec` | 仕様の完全な写し `content` と、その正規化 JSON の `sha256` |
| `params` | 生成パラメータ（`sumitsubo.py` の `generation_params`。worker に渡す値そのもの） |
| `backend` | バックエンド名、Python の版、`requirements-backend.txt` で版固定した依存一式の導入版 `packages`、固定版と違うもの `pin_mismatch`、固定表の `requirements_sha256` |
| `tool` | 墨壺のリポジトリとコミット（`git rev-parse HEAD`。取れなければ null） |
| `result` | 段1〜段3・`overall`・`conformance`、項目別の id／scope／status、検査結果 JSON 全体の正規化 JSON の `sha256` |
| `artifacts` | 生成物（STEP／STL／DXF）の形式・ファイル名・バイト数・`sha256` |
| `identity_note` | ハッシュの意味（決定3）の注記 |

正規化 JSON はキー順の並べ替え・区切りの空白なし・UTF-8 である。
マニフェストには時刻を入れず、同じ入力からは同じバイト列になる。
署名時刻（`built_at`）は forge-attest の証明側に入る。

検査結果 JSON の `spec` が渡した仕様と一致しない場合、マニフェストを作らない
（別の仕様で判定した結果を束ねない）。生成物は検査結果 JSON の `files` に
載ったものだけを、仕様が宣言した書き出しフォルダ（または `--artifacts-dir`）
から読む。シンボリックリンクと、検査結果に記録された大きさとの不一致は
拒否する。

依存の導入版が固定版と違っても、マニフェストの作成は拒否しない。
事実（導入版）を記録し、違いを `pin_mismatch` に並べる。合否の判定は
しない（判定は検査結果と人間のレビューの役目）。

### 決定 3: ハッシュは同定であり、再現性は主張しない

マニフェストのハッシュは「マニフェスト作成時点の成果物の同定」である。
STEP には生成時刻等が入り得るため、同じ仕様から再生成したときにバイト列が
一致することは主張しない。再現性は ADR 0001 決定8のとおり、仕様と版固定で
再生成し、測定値（検査結果）が一致することで示す。再生成した成果物は、
新しいマニフェストとして署名し直す。

### 決定 4: 検証は署名と中身の照合の両方で判定する

`attest.py verify` は次を行う。

1. forge-attest verify でマニフェストの署名を検証する（信頼束・失効一覧・
   時刻・ポリシーは forge-attest の意味のまま）。依存は束ねないため、
   ロック表・許可表は空の表を渡せばよい。
2. 手元の仕様（正規化 JSON）・検査結果（正規化 JSON と要約）・生成物
   （バイト数と SHA-256）を再計算し、マニフェストの記載と照合する。

判定は3値とする。

- `pass`: 署名が `Verified` かつ動作 `pass`、照合がすべて合格。終了コード 0。
- `fail`: 署名が不正・失効・期限切れ・信頼されない鍵・ポリシー違反、
  または照合のいずれかが不合格（生成物の1バイト改変、欠落、仕様や検査結果の
  変更）。forge-attest の動作が `pass_warn`（warn 期間の合格扱い）でも
  合格とは表示せず不合格とする。終了コード 1。
- `unverified`: 署名を検証できなかった（時刻が取れない、信頼束が読めない等の
  forge-attest の実行エラー）。合格と偽らない。終了コード 2。

照合だけが合格で署名を検証できない場合も、合格とは表示しない。

### 決定 5: Atelier へ渡す形式

Atelier（工房の検品室）は次の JSON を読み込んで表示する。Atelier は署名を
再検証せず、`attest.py verify` が出した結果を表示する。

- 検査結果: `sumitsubo.py` の標準出力（`result.json`）。
- マニフェスト: `attest.py manifest` の出力（`manifest.json`）。
- 検証結果: `attest.py verify` の標準出力または `--report`
  （`verify.json`、`sumitsubo-verify-v1`）。キーは `schema`・`part`・
  `manifest_sha256`・`inputs`（照合に使った仕様・検査結果ファイルの生のバイト列の
  SHA-256。`spec_file_sha256`／`result_file_sha256`）・`signature`（`status`／`result`／`action`／`key_id`／
  `verified_at`／`forge_attest_exit`／`forge_attest_report`）・
  `checks`（`id`／`status`／`reason`／`expected`／`actual`）・`verified`・
  `identity_note`。

`inputs` は、表示側が Python と同じ正規化 JSON を再現しなくても（浮動小数の
書き方は言語で異なる）、検証の後に入力ファイルが差し替えられていないことを
生のバイト列のハッシュで確かめるためのものである。

置き場所と表示の規則は Atelier 側の文書（docs/sumitsubo-view.md）に置く。

### 決定 6: 鍵の扱い

秘密鍵はリポジトリに置かない。試験用の鍵は forge-attest の試験
（tools/cli_e2e.py）と同じ作法で、試験の中でラベルから決定的に導出し、
0600 で一時フォルダに書く。信頼束・失効一覧（policy-sign 鍵の署名つき）・
ロック表・許可表も試験の中で作る。本番の鍵保管・CI 署名ジョブの隔離は
forge-attest の G3 提示項目（docs/g3-items.md）の範囲で、本 ADR では決めない。

## 帰結

- CI は forge-attest を固定コミットで取り、その `SIGIL_COMMIT` の Sigil 処理系で
  ネイティブ CLI を作って段4テストを回す。墨壺本体の処理系の固定
  （7a3944f）とは別に、forge-attest 側の固定（9a4210c）でビルドする。
- 試験用の依存として `requirements-test.txt`（cryptography 50.0.2、
  forge-attest の CI と同じ版）を足す。

## 未決定事項

1. 本番の署名鍵の保管場所と、署名を CI で行うか人手で行うか
   （forge-attest の G3 提示項目と併せて所有者が決める）。
2. 墨壺のコミットが未コミット変更を含む状態（作業ツリーの汚れ）を
   マニフェストに記録するかどうか。現状は HEAD のコミットだけを記録する。
3. 段5のアセンブリで、部品ごとのマニフェストをどう束ねるか。
