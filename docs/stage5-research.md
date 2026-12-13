# 段5 設計調査メモ（部品ライブラリ・アセンブリ・PMI、2026-12-13）

[ADR 0006（草案）](decisions/0006-stage5-parts-library-assembly-pmi.md) の根拠となる
調査の記録です。段5の実装は含みません。実測コードと実測時の出力は
[experiments/stage5-20261213/](../experiments/stage5-20261213/) にあります。
DSL の構文は範囲外で、本書の JSON は項目の案です（ADR 0001 未決定事項1のまま）。

対象は汎用製造、保守部品、防災・インフラ維持などの一般用途です。
特定兵器の設計は扱いません。

## 0. 実測の前提

- 版: `requirements-backend.txt` の固定一式（build123d 0.14.0、
  cadquery-ocp-novtk 8.0.1.1.0 = OCCT 8.0.1）。
- 環境: Ubuntu 24.04.5 LTS、Python 3.13、4コア。CI の gate は Python 3.12 で、
  3.12 での再実行は未検証。
- 「実測した」は、この環境でスクリプトを走らせ JSON を確認したことを指します。
  一次資料で確かめたことと、実測で確かめたことは分けて書きます。

## 1. 部品ライブラリ

### 1.1 部品型の候補と優先順位

既存の段1〜3は「板金 L 字ブラケット」1型に固定されています（ADR 0003 決定3、
ADR 0004）。次の型を、(a) 既存の検査器と工法の再利用度、(b) 一般用途での
需要（保守部品・筐体・設備据付）、(c) 段5の他の調査項目（アセンブリ・幾何公差・
PMI）を実証する題材になるか、で並べました。

| 順位 | 部品型（案の id） | 工法 | 再利用できるもの | 新しく要るもの | 理由 |
|---|---|---|---|---|---|
| 1 | 平板パネル `flat_panel`（筐体の蓋・側板・取付板） | sheet_metal | 板厚・穴・端距離・最小穴径・DXF輪郭（曲げなし） | 矩形以外の切欠き（角穴・長穴）の表し方 | 段3までの検査がほぼそのまま使え、型の切り替え（判別子）だけを先に確かめられる |
| 2 | 円形フランジ `round_flange`（配管・軸受の取付座） | machining | 穴・位置公差・体積・質量 | 円周上の穴配置（PCD）、中心穴、machining の規則 | ボルト穴の位置度を基準面・中心穴に対して宣言する題材になり、幾何公差と PMI の実証に向く |
| 3 | 段付きシャフト `stepped_shaft`（ローラ軸・ピン） | machining | 体積・質量・外形 | 段ごとの径と長さ、面取り、はめあい公差（ISO 286）、同軸度・振れ | 回転体の型で、アセンブリ（穴へ通す）とすきま検査の題材になる |
| 後回し | スペーサ／カラー、U 字チャンネル（2曲げ）、標準締結部品 | — | — | 締結部品は生成せず規格品の参照と占有形状だけ持つのが妥当 | 型を増やす前に、判別子・型別必須項目・アセンブリの骨格を固めるほうが先 |

### 1.2 仕様スキーマの拡張方法（共通項目と型別項目）

現行スキーマ（[spec-schema.md](spec-schema.md) §4）の項目を次の2つに分けます。

- **共通項目（全型）**: `name`、`version`、`units`、`coordinate_system`、
  `material`（名前・密度・カタログ参照）、`envelope_mm`、`mass_max_g`、
  `volume_max_cm3`、`clearance`、`manufacturing.process` と共通規則、
  `effects`、新設の `datums`／`geometric_tolerances`（§4）。
- **型別項目**: `part_type`（判別子）と、型ごとの必須寸法 id の集合・
  型ごとの形状要素（穴配置、段、PCD など）・型ごとの製造規則。

実装の形は「判別子つき和型」を推します。

```json
{
  "part_type": "flat_panel",
  "name": "cover_plate", "version": "0.1.0",
  "...共通項目...": "",
  "dimensions": [
    { "id": "length", "nominal_mm": 120, "tol_plus_mm": 0.0, "tol_minus_mm": 0.3 },
    { "id": "width",  "nominal_mm": 80,  "tol_plus_mm": 0.0, "tol_minus_mm": 0.3 }
  ],
  "material": { "name": "aluminum_5052",
    "thickness_mm": { "nominal": 2.0, "tol_plus": 0.1, "tol_minus": 0.1 } },
  "holes": [ { "id": "screw", "centers_mm": [[6, 6], [114, 6]],
    "diameter_mm": { "nominal": 3.4, "tol_plus": 0.1, "tol_minus": 0.0 },
    "position_tol_mm": 0.2, "edge_distance_min_mm": 4 } ]
}
```

- 型ごとの「必須寸法 id 集合」と「対応する工法」は、チェッカ（Sigil）側の
  表として持ちます。段2は既に `flange_length`／`flange_width`／`height` を
  必須として扱っており（ADR 0003 決定3）、これを型ごとの表へ一般化する形です。
- 寸法を自由なキー名のオブジェクトにせず、従来どおり `dimensions` の配列＋
  `id` で持つと、判定器（judge.sigil）の照合ループと出力 `checks` の形を
  変えずに済みます。
- 未知の `part_type`、型と工法の不一致（`round_flange` に `sheet_metal` 等）、
  型の必須 id 欠落は段1で理由付きで弾きます。
- `part_type` 未指定の既存仕様（examples 全件）をどう扱うかは決める必要が
  あります。互換を優先して「未指定は L 字ブラケット」とみなす案と、
  明示必須にして examples を書き換える案があります（ADR 0006 の未決定事項）。

## 2. アセンブリ

### 2.1 配置と拘束の表し方

build123d は `RigidJoint`／`RevoluteJoint` 等の継手を持ち、継手どうしを
`attach` すると部品が移動します（0.14.0 では `connect_to` は非推奨）。
実測では、継手で置いたシャフトと `Location` で直接置いたシャフトの外形箱が
一致しました（`results/assembly_interference.json` の `placement`）。

ただし継手は build123d の API にある機能で、仕様の正本をそれに依存させると
ADR 0001 決定4（判定ロジックはバックエンド非依存）に反します。そこで:

- **正本は解決済みの配置**（部品インスタンスごとの平行移動と回転）とする。
  回転は軸＋角度、または直交行列で表し、チェッカが正規直交性を検査する。
- **拘束は検査として宣言する**（「シャフト軸と穴軸が同軸、許容 0.01mm」
  「パネル下面とブラケット上面が接触」など）。拘束を解いて配置を求める
  ソルバは持たず、宣言された配置が拘束を満たすかを測って照合する。
  これで「宣言と実物が一致しなければ通さない」の形を保てる。

```json
{
  "assembly": "sensor_mount", "version": "0.1.0",
  "units": { "length": "mm", "angle": "deg" },
  "parts": [
    { "instance": "bracket", "spec": { "path": "parts/mounting_bracket.json",
        "name": "mounting_bracket", "version": "0.1.0", "sha256": "…" },
      "placement": { "translation_mm": [0, 0, 0], "rotation": { "axis": [0, 0, 1], "angle_deg": 0 } } },
    { "instance": "cover", "spec": { "path": "parts/cover_plate.json",
        "name": "cover_plate", "version": "0.1.0", "sha256": "…" },
      "placement": { "translation_mm": [0, 0, 30], "rotation": { "axis": [0, 0, 1], "angle_deg": 0 } } }
  ],
  "external": [
    { "instance": "existing_duct", "step": { "path": "env/duct.step", "sha256": "…" },
      "placement": { "translation_mm": [0, 60, 0], "rotation": { "axis": [0, 0, 1], "angle_deg": 0 } } }
  ],
  "interference": {
    "min_gap_mm": 1.0,
    "contact_allowed": [ ["bracket", "cover"] ],
    "pair_overrides": [ { "pair": ["bracket", "existing_duct"], "min_gap_mm": 5.0 } ]
  },
  "constraints": [
    { "id": "cover_on_bracket", "kind": "face_contact",
      "a": "bracket:wall.top", "b": "cover:bottom", "tol_mm": 0.01 }
  ],
  "effects": { "reads": ["spec", "parts", "external_step"], "writes": [ { "format": "step", "dir": "out/" } ],
    "network": "none", "machine_send": false }
}
```

### 2.2 keepout 箱から自由形状の隣接部品へ

段3の `clearance.keepout_box_mm` は保守的な近似です（ADR 0004 決定1）。
自由形状への広げ方は次の2段にします。

1. **アセンブリ内の部品どうし**: 各部品は仕様から生成されるので、
   相手の実形状で交差体積と最小距離を測る。箱は要らない。
2. **仕様を持たない既存物（設備・配管・建屋）**: STEP を外部形状として
   読み、パスと SHA-256 を仕様に書く。読み取りは `effects.reads` に宣言し、
   ハッシュ不一致・未宣言の読み取りは生成前に弾く。段4のマニフェストにも
   外部形状のハッシュを含める。

箱は「形状が無い・出せない相手」の宣言手段として残します。

実測（`cases.freeform_shaft_in_hole_*`）: φ12 の穴に φ10 のシャフトを通すと、
実形状では半径方向すきま 1.0mm で要求 0.8mm を満たし `clear` でした。同じ
シャフトを軸平行の箱（AABB）で近似すると、角が穴の縁を越えて交差体積
14.73mm³ の `interfere` と誤判定されました。箱は配置によっては過剰に厳しく、
穴に通す・斜めに置く部品には向かないことが確かめられました。

箱の誤判定は、穴・凹形状・斜め配置が絡むときに起きやすくなります
（軸平行の平面どうしなら箱と実形状の距離は一致します）。

### 2.3 部品間干渉検査の計算量と build123d で測れる範囲

測れるもの（build123d 0.14.0 のソースと実測で確認）:

- 交差体積: `Shape.intersect` → `BRepAlgoAPI_Common`。体積は交差ソリッドの和。
- 最小距離と最近点: `Shape.distance_to`／`distance_to_with_closest_points`
  → `BRepExtrema_DistShapeShape`。最近点の座標を理由に添えられる。
- 判別: 交差体積＞0 で干渉、体積0かつ距離0で接触、距離が要求未満で
  すきま不足。実測で4状態（interfere 300mm³／touch 0／gap_short 0.5mm／
  clear 2.0mm）を区別できた。**接触（距離0・体積0）は、許可された対でなければ
  すきま不足として落とす**という規則を明示しないと、締結面の接触と誤配置の
  接触を区別できない。
- `Compound.do_children_intersect` もあるが、最初に見つかった1対だけを返し、
  すきまを見ないので、検査器には使わない（全対の結果と理由が要る）。

計算量:

- 部品 n 個の全対は n(n−1)/2 対。1対の費用は面数と曲面の種類に依存する
  （ブール演算と距離計算）。
- 前段で「要求すきま分だけ膨らませた AABB」が重ならない対を外すと、
  詳しい計算は近い対 k だけになる。外した対は AABB 間の距離がすきま以上なので
  実形状の距離も必ずすきま以上で、見落としは起きない（距離は外接箱どうしの
  距離以上になるため）。前段は sweep and prune 等で O(n log n + k) にできる
  （実測スクリプトの前段は単純な全対比較）。
- 実測（10mm 立方体を 10.8mm ピッチの格子に置き、隣とのすきま 0.8mm が要求 1.0mm 未満なので全隣接対がすきま不足。1対の判定は交差体積＋最小距離）:

| n | 全対 | AABB 候補 | 全対の所要 | 絞り込み後の所要 | 違反数（全対／絞り込み） |
|---|---|---|---|---|---|
| 8 | 28 | 28 | 0.06秒 | 0.06秒 | 12／12 |
| 27 | 351 | 158 | 0.69秒 | 0.32秒 | 54／54 |
| 64 | 2,016 | 468 | 3.54秒 | 1.03秒 | 144／144 |
| 125 | 7,750 | 1,036 | 13.0秒 | 2.09秒 | 300／300 |

  立方体は面6枚の最も軽い形状で、実部品（穴・フィレット付き）では1対の費用が
  増える。数十部品までなら単発プロセス束ね型（ADR 0003 決定1）のままで足り、
  百部品を超える規模で常駐ワーカーや並列化を再判断すればよい。
- OCCT には面単位の BVH で近接を調べる `BRepExtrema_ShapeProximity` も
  あるが、今回は実測していない（未検証）。

アセンブリの STEP 往復（`results/assembly_interference.json` の `roundtrip`）:
build123d の `export_step` で3部品（名前つき）を書き出し、`import_step` で
読み戻すと、葉の名前3件がそろい、3対の干渉判定（gap_short／interfere／clear）が
書き出し前と一致しました。書き出しは AP214（build123d の既定）です。

## 3. STEP AP242 PMI

### 3.1 結論

**OCCT 8.0.1 の XDE で、寸法公差・幾何公差・データムを意味的 PMI
（semantic PMI）として AP242 に書き出し、読み戻して値と付着面を照合できる。**
build123d の `export_step` は GD&T を書かない（`STEPCAFControl_Writer` を
使うが `SetDimTolMode` を呼ばず、スキーマも既定の AP214）ため、ワーカー側で
OCP を直接使う書き出し関数が要る。これはバックエンド境界の内側に収まる。

### 3.2 実測の対応表（`pmi_matrix.py`、80×40×3 の板に φ4.5 穴1つ）

書き出しは `write.step.schema = AP242DIS`、`SetDimTolMode(True)`・
`SetMaterialMode(True)`・`SetPropsMode(True)`。読み戻しは
`STEPCAFControl_Reader` で `SetGDTMode`・`SetMatMode`・`SetPropsMode`。
ファイルの `FILE_SCHEMA` は
`AP242_MANAGED_MODEL_BASED_3D_ENGINEERING_MIM_LF {1 0 10303 442 1 1 4}` でした。

| 項目 | 書けた | 読み戻せた | 備考 |
|---|---|---|---|
| 線形距離寸法（x=0 面〜x=80 面、80 +0/−0.5） | ○ `DIMENSIONAL_LOCATION` | ○ 値・許容差・両端の面 | |
| 直径寸法（φ4.5 ±0.1） | ○ `DIMENSIONAL_SIZE` | ○ 値・許容差・円筒面（半径2.25） | |
| 板厚寸法（`Size_Thickness`、上下面） | △ | △ 値・許容差は戻るが付着面は片方（z=0）だけ | サイズ寸法は1形状要素にしか付かない。板厚は2面間の線形距離寸法で書くほうがよい |
| 平面度 0.05（データムなし） | ○ | ○ | |
| 平行度 0.1 \| A | ○ | ○ データム名 A | |
| 位置度 φ0.2 \| A \| B \| C | ○ | ○ 直径公差域・データム3つの順 | |
| 直角度 0.05 \| A | ○ | ○ | |
| データム A/B/C | ○ `DATUM`／`DATUM_SYSTEM` | ○ ただし参照ごとにデータムラベルが増える（A が3件） | 読み戻し側で名前と付着面で重複をまとめる必要がある |
| 材料名・密度 | ○ `REPRESENTATION('material name')`／`('density')` | ○ 名前 aluminum_5052、密度 2.68 | 密度は単位なしの `POSITIVE_RATIO_MEASURE`。単位は仕様側の規約（g/cm³）で補う |
| 検証特性（体積・重心） | ○ `geometric validation property` | ○ 体積 9552.287061574mm³（書いた値との差は 1e−9 未満）・重心 | 生成時の測定値を書き、読み戻しで再測定と照合する往復検査に使える |
| 注記（`XCAFDoc_NotesTool` のコメント） | × | × | ファイルに文字列が無く、読み戻しの注記数も0。OCCT の XDE 文書でも STEP で扱うデータの一覧に注記は無い |
| 図形としての PMI 表示（polyline／tessellated） | × | — | `DRAUGHTING_MODEL` 等は0件。表示用の形状を与えていないため。意味的 PMI だけでは、人が見る注記は CAD 側の描画に任される |

### 3.3 許容差の符号（実測で見つかった注意点）

`pmi_roundtrip.py` で `PLUS_MINUS_TOLERANCE` の `TOLERANCE_VALUE` を確かめました。

| XCAF に渡した値（上／下） | ファイルの lower_bound／upper_bound | 読み戻し（上／下） |
|---|---|---|
| 0.1／0.1 | −0.1／0.1 | 0.1／0.1 |
| 0.0／0.5 | −0.5／0.0 | 0.0／0.5 |
| 0.1／−0.1 | 0.1／0.1 | 0.1／0.1 |

- XCAF の下の許容差は「大きさ（正の値）」の流儀で、書き出し時に符号を反転して
  負の lower_bound を書く。CAx-IF の PMI 推奨実践（v4.0.6）は「下限は通常負、
  上限は正」とし、両方正・両方負もあり得るとしている。
- 負の値を渡すと、ファイルには正の lower_bound が書かれる（意味が変わる）。
- 読み戻しは符号を落として大きさで返す。**OCCT の読み戻しだけでは、
  符号を誤って書いたファイルを見分けられない。**
- 対策: 仕様の `tol_minus` は非負（現行スキーマ §2 と同じ）なので、そのまま
  大きさとして渡す。加えて、書き出した STEP の `TOLERANCE_VALUE` を
  テキストとして読み、lower_bound が −tol_minus であることを別経路で確かめる。

### 3.4 最小の実証方法（段5の PMI 小段で使う形）

1. ワーカーが生成形状を XDE 文書に入れ、仕様の寸法公差・幾何公差・データム・
   材料・検証特性を付けて AP242 で書き出す（`pmi_matrix.py` の `write` 相当）。
2. 同じワーカーの測定モードで GDT モードの読み戻しを行い、各 PMI 項目の
   種類・値・許容差・データム参照・付着面の幾何（平面の向きと位置、円筒の半径と軸）
   を JSON で返す（`read` 相当）。
3. judge.sigil が仕様と照合し、項目ごとに pass／fail を出す。書けない項目
   （注記など）を仕様が求めたら unverified とし、合格と偽らない。
4. 上記 3.3 のテキスト照合を別に行う。

独立した検証器として NIST の STEP File Analyzer and Viewer（SFA）は、意味的 PMI・
図形 PMI・検証特性を CAx-IF 推奨実践への適合として報告できる。ただし動作環境は
Windows 10＋Excel で、CI（Ubuntu）には載らない。今回は使っていない（未検証）。

### 3.5 PMI が向かない／代替が要るもの

- 注記（加工指示の文章など）は OCCT では STEP に書けなかった。正本は仕様の
  JSON に置き、段4のマニフェストに含める（マニフェスト側に持たせる代替）。
- 図形 PMI（人が見る寸法線・枠）は書いていない。必要になれば表示形状を作る
  別の小段にする。意味的 PMI の照合とは独立に扱う。
- 生成形状は理想形状なので、平面度・直角度などの幾何公差を「生成モデルが
  満たすか」測っても、常に満たす（誤差は数値誤差だけ）。モデル上で意味が
  あるのは、(a) 付着面とデータムが正しい種類の面か（平面度は平面、位置度は
  円筒等）、(b) 公称の幾何関係が宣言と矛盾しないか（直角度を付けた面が
  データムと公称で直角か）、(c) PMI に正しく写ったか、の3つ。形状が公差内かは
  製造後の現物検査の領域で、ADR 0001 決定3の「実物＝生成モデル」の範囲外。

## 4. 幾何公差と材料データの正本の置き場

### 4.1 幾何公差

- **正本は部品仕様の JSON**（ADR 0001 決定1「仕様が正本」）。STEP の PMI は
  仕様から生成する写しで、手で直さない。
- 付着先を面の番号ではなく**型が定める名前つき形状要素**で指す
  （例: L 字ブラケットの `base.bottom`、`base.top`、`wall.outer`、
  `end.x0`、`hole:mount_holes[0]`）。ワーカーは段2で既に板厚測定のために
  底板・壁の面を幾何で特定しており（PR #8 のレビュー修正）、同じ特定を
  形状要素名へ一般化する。
- 案:

```json
{
  "datums": [
    { "id": "A", "feature": "base.bottom" },
    { "id": "B", "feature": "wall.outer" },
    { "id": "C", "feature": "end.x0" }
  ],
  "geometric_tolerances": [
    { "id": "wall_perp", "kind": "perpendicularity", "feature": "wall.outer",
      "value_mm": 0.1, "datums": ["A"] },
    { "id": "hole_pos", "kind": "position", "feature": "hole:mount_holes",
      "value_mm": 0.2, "zone": "diameter", "datums": ["A", "B", "C"] }
  ]
}
```

- 種類は ISO 1101 の記号に対応する列挙（平面度・真直度・真円度・円筒度・
  平行度・直角度・傾斜度・位置度・同軸度・対称度・振れ・輪郭度）。
  OCCT の `XCAFDimTolObjects_GeomToleranceType` も同じ種類を持つ（実測で4種を往復）。
- 既存の `holes[].position_tol_mm`（中心間距離の許容）は、位置度を宣言した
  場合との二重宣言になる。両方ある場合の優先と矛盾判定は決める必要がある。

### 4.2 材料データ（密度、曲げ代の K 係数など）

- **正本は版付きの材料カタログ**をリポジトリに置く（例: `materials/catalog.json`、
  材料 id ごとに密度・単位・出典・K 係数表）。部品仕様は
  `material.catalog: { "id": "aluminum_5052", "version": "1" }` で参照する。
- K 係数は材料だけでなく板厚・内側曲げ半径・金型・工法で変わる
  （DIN 6935 は鋼の冷間曲げの展開長さの補正値を扱う規格で、補足1が補正値の
  算出要因を定める）。カタログでは「材料×板厚範囲×R/t 範囲 → K」の表とし、
  表の外は未検証にする。値ごとに出典（社内曲げ試験、加工業者の表など）を書く。
- 現行の K=0.5 固定（ADR 0004 決定4）は、カタログ導入時に「出典なしの既定値」
  として表に残すか、明示宣言を必須にするかを決める。
- 部品仕様に密度を直接書く現行形式は残し、カタログと両方ある場合は一致を
  検査して不一致なら弾く。
- カタログの読み取りは `effects.reads` に `materials` として宣言し、
  カタログのハッシュを段4のマニフェストに含める（ADR 0001 決定6「依存は
  宣言された信頼基盤として一覧化」と同じ扱い）。
- K 係数の値そのものの妥当性は、生成モデルの測定では確かめられない
  （曲げた現物の測定が要る）。カタログに入れても「値の妥当性は未検証」の
  表示は残る。

## 5. 一次資料

- OCCT 8.0.2 STEP Translator ユーザーガイド（`write.step.schema` の値。
  5 = AP242DIS、既定は 1 = AP214CD）:
  https://occt3d.com/dev/doc/overview/html/occt_user_guides__step.html
- OCCT 8.0.2 XDE ユーザーガイド（GD&T を `XCAFDoc_DimTolTool` と
  `XCAFDoc_Dimension`／`XCAFDoc_GeomTolerance`／`XCAFDoc_Datum` で扱い、
  STEP で読み書きできる。注記 `XCAFDoc_NotesTool` は STEP で扱うデータの一覧に無い）:
  https://occt3d.com/dev/doc/overview/html/occt_user_guides__xde.html
- OCCT `BRepExtrema_DistShapeShape` リファレンス:
  https://dev.opencascade.org/doc/refman/html/class_b_rep_extrema___dist_shape_shape.html
- CAx-IF（現 MBx-IF）Recommended Practices for the Representation and Presentation
  of PMI (AP242) v4.0.6（2019-08-15。許容差の上下限の符号、意味的表現と図形表示）:
  https://mbx-if.org/home/wp-content/uploads/2024/06/rec_pracs_pmi_v406.pdf
- NIST STEP File Analyzer and Viewer（意味的 PMI・図形 PMI・検証特性の推奨実践
  適合を報告。Windows 10＋Excel）:
  https://www.nist.gov/services-resources/software/step-file-analyzer-and-viewer
  、ソース: https://github.com/usnistgov/SFA
- ISO 10303-242（Managed model-based 3D engineering）:
  https://www.iso.org/standard/84300.html
- ISO 1101:2017（幾何公差）: https://committee.iso.org/standard/66777.html
- ISO 286-1:2010（サイズ公差の ISO コード方式、はめあい）:
  https://www.iso.org/standard/45975.html
- DIN 6935 Beiblatt 1:2011-10（鋼の冷間曲げ、展開長さ補正値の算出要因）:
  https://din.de/en/wdc-beuth:din21:144420042
- build123d 継手（Joints）文書: https://build123d.readthedocs.io/en/latest/joints.html
- build123d 0.14.0 のソース（`exporters3d.export_step`、`Shape.distance_to`、
  `Mixin3D._intersect`、`Compound.do_children_intersect`）は、版固定の
  wheel を導入して読んだ。

## 6. 未検証の範囲

- Python 3.12（CI と同じ版）での実測スクリプトの再実行。
- AP242 の PMI を他の CAD／ビューア（商用 CAD、NIST SFA 等）で開いたときの
  解釈。今回の照合は OCCT の書き出し→OCCT の読み戻しだけで、同じ基盤の
  共通誤りは残る（ADR 0001 決定4 の限界と同じ）。
- ファイルの AP242 識別子は第1版（`{1 0 10303 442 1 1 4}`）で、現行版の ISO
  10303-242 との差による読み手側の扱い。
- 図形 PMI、注記の代替表現（`DESCRIPTIVE_REPRESENTATION_ITEM` 等を自前で書く案）。
- アセンブリに含めた部品へ PMI を付けた場合（今回は単品のみ）。
- AP242 で書いたアセンブリの往復（今回のアセンブリ往復は AP214）。
- `BRepExtrema_ShapeProximity` による近接判定、百部品超の規模、複雑形状
  （フィレット・自由曲面）での1対あたり費用。
- 円形フランジ・段付きシャフトの生成と測定（部品型は机上の案）。
- K 係数の値の妥当性（現物の曲げ試験が要る）。
