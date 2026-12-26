# 使い方（導入・生成・検査・出所証明・テスト）

> この文書は README の分割で移転した詳細です。入口は [../README.md](../README.md)、文書全体の案内は [README.md](README.md) を参照してください。

## 使い方

Sigil 処理系（`sigil`）と、build123d 入りの Python が必要です。
バックエンド依存は `requirements-backend.txt` で版固定しています
（build123d 0.14.0 を含む依存一式。利用者が導入する非同梱形態が既定です）。

```sh
# バックエンドを venv へ導入する
python3 -m venv .venv
.venv/bin/pip install -r requirements-backend.txt

# 段2・段3: 生成と読み戻し照合（最終 JSON が標準出力へ、終了コードは不合格時1・それ以外0）
# sigil は PATH か --sigil / 環境変数 SIGIL、build123d 入り Python は
# --python / 環境変数 SUMITSUBO_PYTHON で指定する（既定は現在の Python）
python3 sumitsubo.py examples/mounting_bracket.json --python .venv/bin/python
# 宣言フォルダ out/ へ mounting_bracket.step / .stl / .dxf が書き出される

# 段1チェッカだけを実行する
sigil build --raw-argv checker.sigil main -o checker
./checker examples/mounting_bracket.json

# テスト（段1: 正常系・壊した系・任意項目欠落系）
sh test.sh
# テスト（段2: 生成・再生成・宣言ずれ・壊れたSTEP・効果境界・段1不合格）
SUMITSUBO_PYTHON=.venv/bin/python python3 test_stage2.py
# テスト（段3: 干渉・すきま不足・製造規則違反・曲げR・DXF・未宣言系）
SUMITSUBO_PYTHON=.venv/bin/python python3 test_stage3.py
# テスト（段5a: flat_panel正常系・壊した仕様・part_type段1検査・効果境界）
SUMITSUBO_PYTHON=.venv/bin/python python3 test_stage5a.py
# flat_panel の正常仕様
python3 sumitsubo.py examples/cover_plate.json --python .venv/bin/python
# テスト（段5b: 材料カタログ参照・K明示宣言・範囲外K・マニフェストのカタログハッシュ）
SUMITSUBO_PYTHON=.venv/bin/python python3 test_stage5b.py
# 材料カタログ参照の正常仕様（密度とDXF展開幅がカタログ値から計算される）
python3 sumitsubo.py examples/mounting_bracket_catalog.json --python .venv/bin/python
# カタログの場所は --materials で指定できる（既定は materials/catalog.json）
# テスト（段5c: アセンブリ干渉4状態・接触許可・ハッシュ不一致・絞り込み一致・拘束違反）
SUMITSUBO_PYTHON=.venv/bin/python python3 test_stage5c.py
# アセンブリの正常仕様（2部品＋keepout箱。参照パスは仕様ファイル基準）
python3 sumitsubo.py examples/sensor_mount_assembly.json --python .venv/bin/python
# --no-prune で前段の絞り込みをせず全対を詳細測定できる
# テスト（段5d: 幾何公差の正常系・壊した宣言・公称関係矛盾・現物公差の範囲外表示）
SUMITSUBO_PYTHON=.venv/bin/python python3 test_stage5d.py
# 幾何公差の正常仕様（平面度・平行度・直角度・位置度）
python3 sumitsubo.py examples/mounting_bracket_geometric.json --python .venv/bin/python
# テスト（段5e: AP242 PMIの項目ごと往復・符号テキスト照合・注記/図形PMI未検証・改変STEP不合格）
SUMITSUBO_PYTHON=.venv/bin/python python3 test_stage5e.py
# PMI宣言の正常仕様（pmi宣言仕様だけAP242で書き出される）
python3 sumitsubo.py examples/mounting_bracket_pmi.json --python .venv/bin/python
# テスト（段5f: フランジ/シャフト正常系・PCD/段/はめあい/位置度/同軸度の壊した仕様・アセンブリ）
SUMITSUBO_PYTHON=.venv/bin/python python3 test_stage5f.py
# テスト（段6a: spacer／u_channel／標準締結部品参照の正常系・壊した仕様・占有形状の干渉）
SUMITSUBO_PYTHON=.venv/bin/python python3 test_stage6a.py
# 段6b の締結隙間
SUMITSUBO_PYTHON=.venv/bin/python python3 test_stage6b.py
# 段6c のアセンブリAP242往復
SUMITSUBO_PYTHON=.venv/bin/python python3 test_stage6c.py
# 段6d のナット・ワッシャー参照と干渉検査
SUMITSUBO_PYTHON=.venv/bin/python python3 test_stage6d.py
# 段6e の締結部品参照・配置のAP242往復
SUMITSUBO_PYTHON=.venv/bin/python python3 test_stage6e.py
# 段6f の幾何公差の種類拡張（真直度・真円度・円筒度）
SUMITSUBO_PYTHON=.venv/bin/python python3 test_stage6f.py
# 段6g の幾何公差の種類拡張2（傾斜度・対称度・円周振れ・全振れ）
SUMITSUBO_PYTHON=.venv/bin/python python3 test_stage6g.py
# 段6h の線・面の輪郭度、理論形状の参照と AP242 照合
SUMITSUBO_PYTHON=.venv/bin/python python3 test_stage6h.py
# 段6i: Gateの試験列挙の照合（実ファイルとgate.ymlの一致）とその試験
python3 check_gate_tests.py
python3 test_gate_enumeration.py
# 段6j: アセンブリ内部品のPMI書き出しと読み戻し照合
SUMITSUBO_PYTHON=.venv/bin/python python3 test_stage6j.py
# 段6k: 締結部品の寸法PMI往復
SUMITSUBO_PYTHON=.venv/bin/python python3 test_stage6k.py
# 段6aの正常仕様（スペーサ・コの字チャンネル・チャンネル＋スペーサ＋ボルト参照のアセンブリ）
python3 sumitsubo.py examples/spacer.json --python .venv/bin/python
python3 sumitsubo.py examples/u_channel.json --python .venv/bin/python
python3 sumitsubo.py examples/channel_spacer_bolt_assembly.json --python .venv/bin/python
# 切削型の正常仕様（円周穴配置・位置度・PMI往復／段・はめあい・同軸度・PMI往復）
python3 sumitsubo.py examples/round_flange.json --python .venv/bin/python
python3 sumitsubo.py examples/stepped_shaft.json --python .venv/bin/python
# シャフトとフランジのアセンブリ正常仕様（接触許可対の明示宣言で干渉検査を通る）
python3 sumitsubo.py examples/flange_shaft_assembly.json --python .venv/bin/python

# 段4: 出所証明（forge-attest の実行ファイルは --forge-attest か環境変数 FORGE_ATTEST）
python3 sumitsubo.py examples/mounting_bracket.json --python .venv/bin/python > result.json
python3 attest.py manifest --spec examples/mounting_bracket.json --result result.json \
  --out manifest.json --python .venv/bin/python
python3 attest.py sign --manifest manifest.json --key ci.key --trust-bundle bundle.json \
  --revocations revocations.json --out manifest.attest.json \
  --source-commit "$(git rev-parse HEAD)" --clock-error 300
python3 attest.py verify --manifest manifest.json --attest manifest.attest.json \
  --spec examples/mounting_bracket.json --result result.json \
  --trust-bundle bundle.json --revocations revocations.json \
  --lock empty-lock.json --allowlist empty-allowlist.json --clock-error 300 \
  --report verify.json
# 鍵・信頼束・失効一覧・ロック表・許可表の形式は forge-attest の README に従う
# （依存は束ねないので、ロック表・許可表は {"version":"v1","entries":[]} でよい）

# テスト（段4: 正常系・生成物の1バイト改変・仕様/検査結果の変更・マニフェスト改ざん・
# 信頼されない鍵・生成物の欠落・署名を検証できない場合）
.venv/bin/pip install -r requirements-test.txt
FORGE_ATTEST=<forge-attest の実行ファイル> SUMITSUBO_PYTHON=.venv/bin/python \
  .venv/bin/python test_stage4.py
```

出力 JSON には、宣言仕様の写し `spec`、材料カタログの解決結果
`material_catalog`（参照仕様のみ。非参照は null）、生成ファイル一覧 `files`、
検査一覧 `checks`（id／status／scope／measured／declared／reason）、
段2・段3必須集合の判定 `stage2`／`stage3`、総合判定 `overall`、
成果物適合判定 `conformance` が入ります。アセンブリ仕様の出力には
`stage5c` と対・拘束ごとの checks、アセンブリ測定の写し `assembly` が
入ります（部品単体の適合は `part_conformance: "unverified"`）。
部品仕様の出力には段5dの `stage5d`、段5eの `stage5e`、幾何公差の
宣言の写し（`datums`／`geometric_tolerances`）、名前つき形状要素の
測定（`named_features`）、PMI宣言の写し `pmi` と読み戻し項目
`pmi_readback` も入ります。アセンブリ仕様の出力には
`stage5e: "unverified"` も入ります。`examples/` には正常な板金ブラケット仕様
（`mounting_bracket.json`、角原点）、材料カタログ参照の正常仕様
（`mounting_bracket_catalog.json`）、正常な平板パネル仕様
（`cover_plate.json`）、正常な円形フランジ仕様（`round_flange.json`）、
正常な段付きシャフト仕様（`stepped_shaft.json`）、そのアセンブリ仕様
（`flange_shaft_assembly.json`）、
原点が中心で負座標の穴を持つ正常仕様1件と、
意図的に壊した仕様・任意項目を欠いた仕様が項目ごとに入っています。
既存仕様には `part_type: "l_bracket"` を明記しました（未指定は段1で
理由付き不合格です。ADR 0006 未決定事項2の決定）。

