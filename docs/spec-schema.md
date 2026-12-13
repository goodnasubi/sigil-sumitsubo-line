# 設計仕様スキーマ案（段0）

[ADR 0001](decisions/0001-sumitsubo-scope-and-spec-schema.md) 決定 2 の具体案です。
**構文は未決定です。** 本書の宣言例は項目のイメージであり、DSL の構文として
確定したものではありません。構文は段1の実測で決めます。
ただし項目の意味と、項目表・宣言例・JSON案の対応は段0で固定します。

## 1. 項目表

単位は原則 mm（長さ）、g（質量）、g/cm³（密度）、cm³（体積）とし、
項目ごとに明記します。単位の混在は仕様チェッカが弾きます。

| 項目 | 必須／任意 | 単位・型 | 内容 |
|---|---|---|---|
| `part_type` | 必須 | 列挙 | 部品型判別子（段5a・5f、ADR 0006 決定1）。`l_bracket`（板金L字ブラケット）／`flat_panel`（平板パネル、曲げなし）／`round_flange`（円形フランジ、切削、円周穴配置）／`stepped_shaft`（段付きシャフト、切削）。明示必須で、未指定を推測で補わない。未知型・型と工法の不一致・型の必須寸法id欠落は段1で理由付きで弾く |
| `name` | 必須 | 文字列 | 部品名 |
| `version` | 必須 | 文字列 | 仕様の版。仕様を変えたら版も変える |
| `coordinate_system` | 必須 | 文字列＋軸の定義 | 原点・基準面・軸方向。寸法と穴位置はすべてこの座標系で表す。原点の置き方は任意項目 `origin_convention`（`corner`／`center`／`other`）で明示できる（§4） |
| `material.name` | 必須 | 文字列 | 材質（例: aluminum_5052） |
| `material.thickness` | 板金では必須 | mm ±公差 | 板厚 |
| `material.density` | 任意 | g/cm³ | 質量算出用。未指定なら質量検査は未検証（カタログ参照時はカタログ密度を使う） |
| `material.catalog` | 任意 | `{id, version}` | 版付き材料カタログ（`materials/catalog.json`）への参照（段5b、ADR 0006 決定6）。参照時は `effects.reads` に `"materials"` 宣言必須。版不一致・カタログ不在・直接書いた密度との食い違いは段1で理由付きで弾く |
| `material.k_factor` | カタログ参照で曲げ展開にKを使う場合は必須 | `{value, source}` | K係数の明示宣言（段5b、未決定事項4の決定）。出典なしK=0.5を既定値として自動適用せず、カタログ表の該当範囲の値・出典と一致した場合にだけ使う。宣言が無い場合と表の範囲外はK・DXFが未検証 |
| `mass_max` | 任意 | g | 質量の上限。未指定なら質量の上限照合は未検証 |
| `volume_max` | 任意 | cm³ | 体積の上限。未指定なら体積の上限照合は未検証（体積の測定値自体は質量算出に使う） |
| `envelope` | 必須 | mm（3軸） | 外形が収まる上限の箱 |
| `dimensions` | 必須 | mm ±公差 の一覧 | 主要寸法（長さ、幅、高さ、曲げ位置等）。各項目に id を付ける |
| `holes` | 任意 | 一覧 | 穴ごとに、中心位置（座標系基準）、穴径とその公差、位置公差、端部距離の下限。追加キー `bolt_circle_diameter_mm`（PCD、`round_flange` の `bolt_holes` のみ）と `fit`（ISO 286はめあい記号、段5f）を持てる |
| `steps` | `stepped_shaft` では必須 | 一覧 | 段宣言（段5f）。段ごとに `{id, diameter_mm: {nominal, fit, upper_deviation_mm, lower_deviation_mm}, length_mm: {nominal, tol_plus, tol_minus}}`。2段以上、長さ合計は `overall_length` と一致必須 |
| `clearance.keepout_ref` | 任意 | 文字列 | 隣接部品の名前（参照名） |
| `clearance.keepout_box_mm` | 任意 | mm（min/max の3軸） | 隣接部品の占有領域（軸平行の箱）。干渉してはならない。未宣言なら干渉検査は未検証（ADR 0004 決定1） |
| `clearance.min_gap_mm` | keepout 指定時は必須 | mm | 最小すきま |
| `manufacturing.process` | 必須 | 列挙 | 工法（sheet_metal／machining／3d_print 等） |
| `manufacturing.rules` | 任意 | 数値・関係制約の一覧、または版付き規則セット参照 | 最小肉厚、最小穴径、最小フランジ等の数値と、「曲げ半径は板厚以上」のような関係制約。未指定の規則に対応する検査は未検証 |
| `effects.reads` | 必須 | 一覧 | 読み取り対象（仕様、材料データ等） |
| `effects.writes` | 必須 | 一覧 | 書き出し先（指定フォルダ）と形式（STEP／STL／DXF 等） |
| `effects.network` | 必須 | 列挙 | 通信の有無。既定は `none` |
| `effects.machine_send` | 必須 | 真偽 | 製造機への直接送信。真の場合は人間の承認境界が必須（ADR 0001 決定 7） |
| `datums` | 任意 | 一覧 | データム宣言 `{id, feature}`（段5d、ADR 0006 決定5）。`feature` は型が定める名前つき形状要素（例 `base.bottom`、`hole:mount_holes`） |
| `geometric_tolerances` | 任意 | 一覧 | 幾何公差宣言 `{id, kind, feature, value_mm, datums, zone}`（段5d）。種類は平面度・平行度・直角度・位置度・同軸度の5種に、段6fで真直度・真円度・円筒度の形状公差3種を加えた8種。現物が公差内かは製造後検査の領域で未検証と明示する |
| `pmi` | 任意 | オブジェクト | AP242意味的PMIの明示宣言（段5e、ADR 0006 決定7）。存在自体が宣言で、`{}` でよい。許可キーは `notes`（注記自由文の配列）と `graphical`（図形PMI要求の真偽）のみ。宣言仕様だけSTEPをAP242で書き出し、宣言なしの部品はAP214のまま。`effects.writes` への `step` 宣言が必須。注記・図形PMIは書けず、要求したら未検証 |

規則:

- 必須項目の欠落、材料未指定、効果未宣言は仕様チェッカが理由付きで
  弾きます（段1）。
- 任意項目が無い場合、それに依存する検査は「未検証」と表示し、
  合格と偽りません（ADR 0001 決定 3）。例: `material.density` が
  無ければ質量検査は未検証、`clearance.keepout` が無ければ干渉検査は
  未検証、`manufacturing.rules` に無い規則はその規則の検査が未検証です。
- 宣言された項目に対応する検査は、その部品の必須検査です。総合判定の
  規則は ADR 0001 決定 3 に定めます。

## 2. 公差の表し方

- 寸法は「基準値 ±公差」で書きます（例: `3.0mm ±0.1mm`）。
  上下で異なる場合は「基準値 +上限偏差 / −下限偏差」で書きます
  （例: `80mm +0.0mm / -0.5mm`）。
- 上限・下限だけが意味を持つ項目は不等式で書きます
  （例: 外形は `80mm × 40mm × 30mm 以内`、端部距離は `6mm 以上`）。
- 偏差の大きさは非負とし、片側ゼロ（`+0.0mm` 等）を許容します。
  両側ゼロは完全一致の要求になるため、寸法・穴径・板厚では矛盾として
  弾きます（測定誤差の扱いは未決定事項のため）。
- 正の大きさを持つ寸法（長さ、穴径、板厚等）では、公差を引いた下限が
  0以下になる宣言を矛盾として弾きます。位置座標にはこの制約を
  適用しません（原点近くでは位置公差が座標値より大きくてよいため）。
- 幾何公差は `datums`／`geometric_tolerances` で表します（段5d、§4）。公差値は正の大きさ（mm）で、位置度・同軸度は直径公差域（`zone: diameter`）を明示します。
- はめあい偏差（段5f）は符号付きで表します。段径の上限／下限偏差は
  両方負（例 `g6`）にもなり得るため、非負の `tol_plus`／`tol_minus`
  では表さず、`upper_deviation_mm`／`lower_deviation_mm` に符号付きで
  書きます。生成径は偏差帯の中点です。
- 寸法公差の `tol_minus` は非負の大きさです。AP242 PMIへは非負で渡し、STEPテキストの `TOLERANCE_VALUE` の `lower_bound` が `-tol_minus` になることを別経路で照合します（段5e、§4）。

## 3. 宣言例（板金ブラケット、構文は未決定のイメージ）

§4 の JSON と同一仕様です。

```text
part mounting_bracket {
  name: "mounting_bracket"
  version: "0.1.0"
  coordinate_system: 原点は底面フランジの角、x=長さ方向、y=幅方向、z=高さ方向
  material: aluminum_5052, thickness: 3.0mm ±0.1mm, density: 2.68g/cm3
  mass_max: 60g
  volume_max: 20cm3
  envelope: 80mm × 40mm × 30mm 以内
  dimensions:
    flange_length: 80mm +0.0mm / -0.5mm
    flange_width: 40mm ±0.5mm
    height: 30mm ±0.5mm
  holes: 4 × φ4.5mm ±0.1mm
    中心位置 (x, y): (10, 10), (70, 10), (10, 30), (70, 30)
    位置公差 ±0.2mm, 端部距離 6mm 以上
  clearance: 隣接部品 keepout と干渉しないこと（最小すきま 1.0mm）
  manufacturing: sheet_metal
    rules: 曲げ内側半径 3mm 以上かつ板厚以上、最小穴径 3mm、最小フランジ 10mm
  effects:
    reads: [spec]
    writes: [step -> out/, stl -> out/]
    network: none
    machine_send: false
}
```

## 4. 機械可読な仕様一覧（JSON）の項目案

仕様チェッカ（段1）は、仕様を次の形の JSON で出す想定です。
人間がレビューする一覧と、検査器が照合する宣言は、同じ JSON を正とします。
以下は §3 と同一仕様です。

```json
{
  "name": "mounting_bracket",
  "part_type": "l_bracket",
  "version": "0.1.0",
  "units": { "length": "mm", "mass": "g", "density": "g/cm3", "volume": "cm3" },
  "coordinate_system": {
    "origin": "base_flange_corner",
    "origin_convention": "corner",
    "axes": { "x": "length", "y": "width", "z": "height" }
  },
  "material": {
    "name": "aluminum_5052",
    "thickness_mm": { "nominal": 3.0, "tol_plus": 0.1, "tol_minus": 0.1 },
    "density_g_cm3": 2.68
  },
  "mass_max_g": 60,
  "volume_max_cm3": 20,
  "envelope_mm": { "x_max": 80, "y_max": 40, "z_max": 30 },
  "dimensions": [
    { "id": "flange_length", "nominal_mm": 80, "tol_plus_mm": 0.0, "tol_minus_mm": 0.5 },
    { "id": "flange_width", "nominal_mm": 40, "tol_plus_mm": 0.5, "tol_minus_mm": 0.5 },
    { "id": "height", "nominal_mm": 30, "tol_plus_mm": 0.5, "tol_minus_mm": 0.5 }
  ],
  "holes": [
    { "id": "mount_holes",
      "centers_mm": [[10, 10], [70, 10], [10, 30], [70, 30]],
      "diameter_mm": { "nominal": 4.5, "tol_plus": 0.1, "tol_minus": 0.1 },
      "position_tol_mm": 0.2, "edge_distance_min_mm": 6 }
  ],
  "clearance": { "keepout_ref": "adjacent_part",
    "keepout_box_mm": { "min_mm": [0, 0, 10], "max_mm": [80, 30, 30] },
    "min_gap_mm": 1.0 },
  "manufacturing": {
    "process": "sheet_metal",
    "rules": {
      "bend_radius_min_mm": 3.0,
      "bend_radius_min_vs_thickness": ">= material.thickness",
      "hole_diameter_min_mm": 3.0,
      "flange_min_mm": 10.0,
      "wall_min_mm": 2.0
    }
  },
  "effects": {
    "reads": ["spec"],
    "writes": [
      { "format": "step", "dir": "out/" },
      { "format": "stl", "dir": "out/" },
      { "format": "dxf", "dir": "out/" }
    ],
    "network": "none",
    "machine_send": false
  }
}
```

検査結果（段2以降）も JSON で出し、項目ごとに
`pass`（合格）／`fail`（不合格）／`unverified`（未検証）と、
測定値・宣言値・判定理由を含める想定です。総合判定も同じ3状態で出します
（規則は ADR 0001 決定 3）。項目の詳細は段2で固定します。

段1チェッカの出力 JSON は、入力宣言の完全な写しを `spec` オブジェクトに
含めます（`units`、`coordinate_system`、`mass_max_g`、`volume_max_cm3`、
`clearance`、`manufacturing` を含む全項目）。要約項目だけでは、質量上限や
製造条件などが異なる宣言が同一レポートになり得るため、検査結果と一緒に
読む宣言の正本は `spec` です。

原点規約と穴の検査:

- `envelope_mm` は外形が収まる上限の箱であり、部品が座標系の
  `[0, x_max] × [0, y_max]` を占めることは意味しません。原点が部品中心等
  の場合、穴中心の座標は負にもなり得ます。
- 穴中心の範囲・端距離・板端跨ぎ検査は、原点が角である規約が明示された
  場合に限って行います。角原点規約とは、原点が穴配置面の角にあり、
  x 方向へ `envelope_mm.x_max`、y 方向へ `envelope_mm.y_max` まで部品が
  占める宣言です。明示の方法は `coordinate_system.origin_convention` に
  `"corner"` と書くことです。`origin_convention` が指定されている場合は
  その値が優先し、`origin` の名前では判定しません。
  `origin_convention` が未指定の場合は、この
  例（`origin: "base_flange_corner"`）との互換のため、`origin` が
  `"corner"` そのものか `"_corner"` で終わる場合だけ角原点とみなします。
- `origin_convention` が `"center"`／`"other"` の場合、および原点規約が
  判定できない場合は、穴中心の範囲・端距離・板端跨ぎ検査を
  `unverified` とし、その理由を検査結果に明示します。正常な負座標の穴を
  弾くことはしません（例: `examples/center_origin_bracket.json`）。
  実際の配置範囲が宣言される段以降で、この検査は実範囲に対して行います。

段3の検査（ADR 0004）:

- 干渉は `keepout_box_mm` の箱と生成物の交差体積・最小距離で照合します。
  箱が未宣言なら干渉検査は未検証です。
- 製造規則は最小穴径・最小フランジ（脚長の小さい方）・最小肉厚
  （`wall_min_mm`）・曲げ半径を、読み戻し測定値で照合します。
  規則が未宣言の項目は未検証です。
- DXF展開輪郭の展開幅は曲げ代の近似式で求めます。K係数は
  カタログ参照仕様ではカタログ値、非参照仕様では従来近似K=0.5です。
  近似の妥当性そのものは未検証であり、検査は宣言と近似式どおりに
  書き出され読み戻せることまでを確かめます。

段5a・5fの部品型（ADR 0006 決定1・決定8の5a／5f行）:

- 共通項目は `part_type`、`name`、`version`、`units`、`coordinate_system`、
  `material`、`envelope_mm`、`mass_max_g`、`volume_max_cm3`、`clearance`、
  `manufacturing`、`effects`、`holes`（任意）、`steps`
  （`stepped_shaft` のみ）、`datums`／
  `geometric_tolerances`（任意、段5d）、`pmi`（任意、段5e）です。寸法は従来どおり
  `dimensions` 配列に `id` で持ちます。
- 型別項目は必須寸法id集合と許される工法・規則です。
  `l_bracket` は `sheet_metal` で必須id `flange_length`／`flange_width`／
  `height`。`flat_panel`（筐体パネル・取付板）は `sheet_metal`・曲げなしで
  必須id `length`／`width`、板厚は `material.thickness_mm` が z 方向の
  外形です。`flat_panel` へ曲げ半径規則や `flange_min_mm` を宣言すると
  型矛盾として段1で弾きます。
  `round_flange`（取付座）は `machining` で必須id `outer_diameter`／
  `flange_thickness`／`bore_diameter` と必須穴グループ `bore`（中央穴）／
  `bolt_holes`（円周穴）。`stepped_shaft`（ローラ軸・ピン）は
  `machining` で必須id `overall_length` と `steps` 2段以上です。
  切削型へ `material.thickness_mm`・曲げ規則・`flange_min_mm`・
  `material.k_factor`・DXF書き出しを宣言すると型矛盾として段1で弾きます。
  シャフトへ `holes`、シャフト以外へ `steps` の宣言も型矛盾です。
- `part_type` は明示必須です（ADR 0006 未決定事項2の決定、2026-12-13）。
  既存の L字ブラケット仕様には `part_type: "l_bracket"` を明記します。
  未指定の仕様は段1で理由付き不合格になります。
- `flat_panel` の正常例は `examples/cover_plate.json` です。生成・
  STEP/STL（DXFも宣言時）書き出し・読み戻し測定・判定で、外形・穴径／位置・
  板厚・端距離（読み戻し外形の端まで）・DXF輪郭（曲げなしのため
  `length` × `width` そのまま、曲げ線なし）を照合します。

段5bの材料カタログ（ADR 0006 決定6・決定8の5b行）:

- カタログは `materials/catalog.json` に置きます。形式は
  `{"schema": "sumitsubo-material-catalog-v1", "version": "1",
  "materials": [{"id": ..., "density": {"value": ..., "unit": "g/cm3",
  "source": ...}, "k_factor_table": [{"process": ...,
  "thickness_mm": {"min": ..., "max": ...},
  "bend_radius_over_thickness": {"min": ..., "max": ...},
  "k_factor": ..., "source": ...}]}]}` で、範囲は両端を含みます。
  密度とK係数の値ごとに出典（`source`）が必須で、出典が無い場合は
  「出典なし」と明記します（捏造しません）。
- 部品仕様は `material.catalog: {"id": "aluminum_5052", "version": "1"}`
  で参照します（`material.name` と `id` は一致必須）。カタログ読み取りは
  `effects.reads` に `"materials"` の宣言が必須で、未宣言の場合は
  カタログを読まず段1で理由付き不合格になります。版不一致、カタログ不在、
  材料id不在、直接書いた `density_g_cm3` とカタログ密度の食い違いも
  段1で弾きます。カタログの場所は駆動部・チェッカ・出所証明CLIの
  `--materials` で指定でき、既定は `materials/catalog.json` です。
- 解決は段1チェッカが行い、解決結果（密度・K・出典）とカタログの
  SHA-256 が検査結果の `material_catalog` に載ります。質量はカタログ密度、
  DXF展開幅はカタログKで計算し、判定器が仕様の参照・明示宣言と照合します。
  カタログのハッシュは段4マニフェストにも入り、改変で検証が落ちます。
- K係数の明示宣言（未決定事項4の決定）: 出典なしK=0.5は既定値として
  自動適用しません。カタログ参照仕様が曲げ展開にKを使う場合は
  `material.k_factor: {"value": 0.5, "source": "出典なし（...）"}` を
  明示宣言し、カタログ表の該当範囲（工法×板厚範囲×内側曲げ半径/板厚範囲）
  の値・出典と一致した場合にだけ使います。明示宣言が無い場合と表の
  範囲外の場合は `k_factor` と `dxf_flat_pattern` が `unverified` になり、
  DXFは書き出されません。K値の妥当性は未検証である表示を残します。
  既存の非参照仕様は互換のため従来近似K=0.5のままです。
- 正常例は `examples/mounting_bracket_catalog.json`（直接密度なし、
  カタログ密度とKで質量・DXFを計算）、未宣言読み取りの壊した例は
  `examples/invalid_material_catalog_undeclared.json` です。


段5fの切削型・円周穴配置・はめあい（ADR 0006 決定1・5・7・8の5f行）:

- 座標規約は板金型と統一します。軸は z 方向、原点は外形箱の角
  （`origin_convention: corner`、`axes` は x=length／y=width／z=height）、
  中心は（最大径/2、最大径/2）、z=0が底面・端面、`envelope_mm` は
  外形箱上限です。外形照合はフランジが x/y=外径公差・z=厚さ公差、
  シャフトが x/y=最大段の偏差帯・z=全体長さ公差です。体積・質量上限は
  従来どおり読み戻し測定で照合します。
- `round_flange`: `bore` は中心に1つで、径が `bore_diameter` 寸法と
  一致必須です。`bolt_holes` は `bolt_circle_diameter_mm`
  （`{nominal, tol_plus, tol_minus}`、PCD）の宣言が必須で、3つ以上の
  中心がフランジ中心からPCD/2の距離にあり、等間隔（重心が中心に一致し、
  最近傍弦長と角度間隔がそろう）でなければ段1で弾きます。PCD最大値＋穴径最大値が
  外径を超える場合と、中央穴と重なる場合も弾きます。判定器は測定中心の
  PCD・重心・弦長を `bolt_circle`（`scope=stage2`、必須）で照合します。
  穴グループの追加キー `fit`（例 `"H7"`）を宣言した場合は、径公差が
  ISO 286偏差帯と一致しなければ弾きます。
- `stepped_shaft`: `steps` の各段は `{id, diameter_mm: {nominal, fit,
  upper_deviation_mm, lower_deviation_mm}, length_mm: {nominal, tol_plus,
  tol_minus}}` です。idは一意、段は2〜9段、長さ合計は `overall_length`
  の基本寸法と一致必須です。偏差は符号付きで、はめあい記号から計算した
  ISO 286偏差と一致しなければ弾きます。生成径は偏差帯の中点です。
  判定器は段ごとの測定径（偏差帯内）・段長さ・開始位置（z）・軸中心を
  `shaft_steps`、記号と偏差の一致を `iso286_fit`（いずれも
  `scope=stage2`、必須）で照合します。`wall_min_mm` は最小段径、
  フランジではフランジ厚さで照合します。シャフトの板厚チェックは
  対象外として任意の未検証で明示します。
- ISO 286の対応範囲は、穴 `H7`、軸 `f7`／`g6`／`h6`／`h7`／`k6`／
  `m6`／`n6`／`p6`、基本寸法120mm以下（寸法範囲は下限超〜上限以下）
  です。範囲外の記号・寸法は未検証として受け付けず、理由付きで弾きます。
  偏差（µm、上限／下限）は次の表のとおりです。

  | 基本寸法mm | H7 | f7 | g6 | h6 | h7 | k6 | m6 | n6 | p6 |
  |---|---|---|---|---|---|---|---|---|---|
  | ≤3 | +10/0 | -6/-16 | -2/-8 | 0/-6 | 0/-10 | +6/0 | +8/+2 | +10/+4 | +12/+6 |
  | 3–6 | +12/0 | -10/-22 | -4/-12 | 0/-8 | 0/-12 | +9/+1 | +12/+4 | +16/+8 | +20/+12 |
  | 6–10 | +15/0 | -13/-28 | -5/-14 | 0/-9 | 0/-15 | +10/+1 | +15/+6 | +19/+10 | +24/+15 |
  | 10–18 | +18/0 | -16/-34 | -6/-17 | 0/-11 | 0/-18 | +12/+1 | +18/+7 | +23/+12 | +29/+18 |
  | 18–30 | +21/0 | -20/-41 | -7/-20 | 0/-13 | 0/-21 | +15/+2 | +21/+8 | +28/+15 | +35/+22 |
  | 30–50 | +25/0 | -25/-50 | -9/-25 | 0/-16 | 0/-25 | +18/+2 | +25/+9 | +33/+17 | +42/+26 |
  | 50–80 | +30/0 | -30/-60 | -10/-29 | 0/-19 | 0/-30 | +21/+2 | +30/+11 | +39/+20 | +51/+32 |
  | 80–120 | +35/0 | -36/-71 | -12/-34 | 0/-22 | 0/-35 | +25/+3 | +35/+13 | +45/+23 | +59/+37 |

  出典（2026-12-13にWebで確認した公知の表。複数表で値の一致を確認。
  規格原文そのものは未確認であり、その範囲は未検証です）:
  https://camp-manufacturing.com/shaft-tolerance-chart/
  （IS 919 (Part 2):1993 が ISO 286-2:1988 と同一である旨と表を明記）、
  https://mlc.org.uk/guides/iso-tolerance-fits-chart 、
  https://www.baouch.fr/en/blog/ajustements-iso-286-tableau-h7-g6/
  （ISO 286-2の表の値である旨）。IT等級値の裏付け:
  https://ertas.engineering/en/resources/iso-286-fits-it-grades
  （ISO 286-1:2010 Table 1）。
- 名前つき形状要素は、フランジが平面 `flange.bottom`／`flange.top` と
  軸要素 `flange.outer`（外周円筒）・`hole:bore`・`hole:bolt_holes`、
  シャフトが平面 `shaft.face0`〜`shaft.faceN`（段境界の端面・肩面、
  N=段数）と軸要素 `shaft:<段id>` です。軸要素は穴と同じ種類として
  位置度・同軸度の付着先と同軸度のデータムにでき、直角度のデータムは
  平面だけでなく軸も許します（公称関係は面法線と軸方向の平行、または
  軸どうしの直角まで検査）。
- PMI付着対応（段5eの仕組み）: フランジは `outer_diameter`
  （直径寸法→`flange.outer`）、`flange_thickness`（線形距離→
  `flange.bottom`–`flange.top`）、`bore_diameter`（直径寸法→
  `hole:bore`。穴径PMIと同じ項目がもう1件書かれ、2件とも照合します）。
  シャフトは `overall_length`（線形距離→`shaft.face0`–`shaft.faceN`）と
  段ごとの段径（直径寸法→`shaft:<段id>`、`pmi_step_diameter:<段id>`）・
  段長さ（線形距離→段境界面の対、`pmi_step_length:<段id>`）です。
  段径PMIは、負の上限許容差をOCCTへ渡すと読み戻し値が壊れる実測のため、
  偏差帯の中点を値、帯の半幅を上下許容差とする限界値等価形で書きます
  （許容限界は基本寸法＋下限偏差〜＋上限偏差と同じ。偏差帯そのものは
  仕様JSONが正本です）。参照されていないデータムは書き出しても
  読み戻しに現れない実測があるため、データムは幾何公差から参照される
  宣言だけが往復します（未参照データムの往復は未検証）。
- 正常例は `examples/round_flange.json`（外径80・厚さ10・中央穴φ20 H7・
  ボルト穴φ6×4・PCD60、位置度とPMI宣言つき）、
  `examples/stepped_shaft.json`（全体長さ70、段はφ20 g6／φ30 h6／
  φ20 g6、同軸度・端面直角度とPMI宣言つき）、アセンブリ正常例は
  `examples/flange_shaft_assembly.json`（シャフトの段1が中央穴内、
  つば下面がフランジ上面に接触。接触許可対の明示宣言で段5c干渉検査を
  通ります）です。

段5dの幾何公差（ADR 0006 決定5・決定8の5d行）:

- `datums` は `[{"id": "A", "feature": "base.bottom"}]`、`geometric_tolerances`
  は `[{"id": "wall_perp", "kind": "perpendicularity",
  "feature": "wall.outer", "value_mm": 0.1, "datums": ["A"]},
  {"id": "hole_pos", "kind": "position", "feature": "hole:mount_holes",
  "value_mm": 0.4, "zone": "diameter", "datums": ["A", "B", "C"]}]`
  の形です。付着先は面の番号ではなく、型が定める名前つき形状要素で
  指します。平面要素は `l_bracket` が `base.bottom`／`base.top`／
  `base.front`／`wall.outer`／`wall.inner`／`wall.top`／`end.x0`／
  `end.x1`、`flat_panel` が `panel.bottom`／`panel.top`／
  `panel.edge_x0`／`panel.edge_x1`／`panel.edge_y0`／`panel.edge_y1`、
  `round_flange` が `flange.bottom`／`flange.top`、
  `stepped_shaft` が `shaft.face0`〜`shaft.faceN` で、穴は
  `hole:<穴id>`、軸要素は `flange.outer` と `shaft:<段id>` です
  （段5f節も参照）。
- 種類は ISO 1101 の記号に対応する列挙で、実装範囲は平面度
  （`flatness`、⏥）・平行度（`parallelism`、∥）・直角度
  （`perpendicularity`、⊥）・位置度（`position`、⌖）・同軸度
  （`coaxiality`、◎）の5種に、段6fで真直度（`straightness`、―）・
  真円度（`circularity`、○）・円筒度（`cylindricity`、⌭）、段6gで傾斜度
  （`angularity`、∠）・対称度（`symmetry`、⌯）・円周振れ（`circular_runout`、↗）・
  全振れ（`total_runout`、↗↗）と、[段6h](#段6h-輪郭度と理論寸法)で線・面の輪郭度を加えた14種です
  （[段6f](#段6f-幾何公差の種類拡張)・[段6g](#段6g-幾何公差の種類拡張2)）。それ以外の種類は未対応として段1で
  理由付きで弾きます。平面度にはデータムを宣言できません。平行度・
  直角度・同軸度にはデータムがちょうど1つ、位置度には1〜3つ必要です。
  平面度・平行度の付着先は平面、位置度・同軸度の付着先は穴・軸要素、
  直角度の付着先は平面または穴・軸要素です。平行度・位置度のデータムは
  平面、直角度のデータムは平面または軸要素、同軸度のデータムは
  穴・軸要素です。位置度・同軸度は直径公差域
  （`zone: diameter`）の明示が必須で、他の種類には `zone` を宣言
  できません。`value_mm` は正でなければならず、id の重複、同じ種類・
  同じ付着先の重複、存在しない形状要素、未定義データム、データムが
  付着先自身を指す宣言は段1で弾きます。
- 位置度と `holes[].position_tol_mm` の等価（ADR 0006 未決定事項6の
  決定）: `position_tol_mm` は中心ずれの半径方向の許容、位置度は直径
  公差域なので、両方宣言した場合は `value_mm = 2×position_tol_mm` で
  なければ段1で理由付き不合格になります。
- モデル上検査（未決定事項1の決定）: ワーカーが実形状の平面・円筒面
  から名前つき形状要素を特定して法線・面上の点・穴軸を測定し
  （結果JSONの `named_features`）、判定器が宣言ごとに
  `geometric_tolerance:<id>`（`scope=stage5d`、必須）で付着先・
  データムの種類適合と公称幾何関係（平行度の面が平行、直角度の面・
  穴軸がデータム面と直角、直角度の面法線がデータム軸と平行、位置度の
  穴軸が第一データム面と直角で
  データム面どうしが直角かつ中心ずれが直径公差域の半径以内、同軸度の
  軸が公称で同軸）を照合します。不合格なら総合判定も `fail` です。
  宣言の写し（`datums`／`geometric_tolerances`）も結果JSONに含め、
  段5eのPMI照合へ接続します。未宣言の場合は `stage5d` が
  `unverified` で、幾何公差の検査は任意（`scope=optional`）の未検証と
  表示します。
- 現物が公差内かどうかは製造後検査の領域であり、生成モデルでは
  検証できません。宣言がある場合は `geometric_tolerance_physical`
  （`scope=optional`、`unverified`）で範囲外・未検証と毎回明示し、
  総合判定は落としません。モデル上検査の合格は現物の公差内を
  意味しません。
- 正常例は `examples/mounting_bracket_geometric.json`、壊した例は
  `examples/invalid_geometric_position_mismatch.json`（位置度の等価違反）と
  `examples/invalid_geometric_unknown_feature.json`（存在しない形状要素）です。

段5eのAP242意味的PMI（ADR 0006 決定7・決定8の5e行、未決定事項3の決定）:

- `pmi` は部品仕様の任意トップレベル項目で、存在自体がAP242意味的
  PMIの明示宣言です。形は `"pmi": {}`、`"pmi": {"notes": ["..."]}`、
  `"pmi": {"graphical": true}` のいずれかで、許可キーは `notes` と
  `graphical` のみです（未知キーは段1で理由付き不合格）。`notes` は
  空でない文字列の配列、`graphical` は真偽です。`pmi` 宣言には
  `effects.writes` への `step` 書き出し宣言が必須です。アセンブリ
  仕様に `pmi` は宣言できません（未知項目として弾かれます）。
- 書き出し先の決定（未決定事項3）: `pmi` 宣言仕様だけAP242
  （`FILE_SCHEMA` は `AP242_MANAGED_MODEL_BASED_3D_ENGINEERING_MIM_LF`）で
  書き出し、宣言なしの部品は従来どおりAP214のままです。
  仕様に書いていない出力形式変更はしません。
- 書ける項目（実測、OCCT 8.0.1）: 宣言寸法と板厚の寸法公差
  （板厚はサイズ寸法でなく2面間の線形距離寸法。付着面対応は
  `l_bracket` が `flange_length`: `end.x0`–`end.x1`、
  `flange_width`: `base.front`–`wall.outer`、`height`:
  `base.bottom`–`wall.top`、板厚: `base.bottom`–`base.top`。
  `flat_panel` が `length`: `panel.edge_x0`–`panel.edge_x1`、
  `width`: `panel.edge_y0`–`panel.edge_y1`、板厚:
  `panel.bottom`–`panel.top`。切削型の付着対応と段径PMIの限界値等価形は
  段5f節）、穴径（穴グループごとに各中心の
  円筒面へ直径寸法1件）、幾何公差（段6fの形状公差3種を含む。付着先が平面なら1件、
  穴グループなら穴ごとに1件。位置度・同軸度は直径公差域、
  データム参照は宣言順）、データム（平面は1件、穴グループは全穴面を
  持つパターンデータム1件）、材料名と密度（直接宣言または材料
  カタログ解決値。密度は単位なしの比 `POSITIVE_RATIO_MEASURE` で
  書かれ、単位g/cm³は仕様の規約で補います）、検証特性
  （生成時の体積・重心）。
- 照合（`scope=stage5e`、必須）: 読み戻し項目ごとに種類・値・
  許容差・公差域・データム参照の順序・付着面幾何（平面は同一平面、
  円筒は中心と径）を仕様と照合し、項目数で余分なPMIも検出します。
  検証特性は読み戻し形状の再測定（体積・重心）と照合します。
  許容差符号はSTEPテキストの `TOLERANCE_VALUE` の
  `(lower_bound, upper_bound)` が `(-tol_minus, tol_plus)` の集合と
  一致することを別経路で照合します。結果JSONには `stage5e`、
  `pmi`（宣言の写し）、`pmi_readback`（読み戻し項目）が出ます。
  `pmi` 未宣言の場合は `stage5e` が `unverified` で、PMI検査は
  任意（`scope=optional`）の未検証と表示し、総合判定は落としません。
- 書けない項目・未検証の範囲: 注記自由文（`pmi.notes`）はOCCT XDE
  ではSTEPに書けないため、要求されたら `pmi_notes`
  （`scope=stage5e`）が `unverified` になり総合も未検証になります
  （正本は仕様JSONに置き、段4マニフェストに含めます）。図形PMI
  （人が見る寸法線・枠）は書いていません。`pmi.graphical: true` の
  要求は `pmi_graphical`（`scope=stage5e`）が未検証になり、要求が
  無い場合も書いていない旨を任意の未検証で明示します。付着面対応の
  無い寸法id、密度未宣言時の材料（0で代用しません）も未検証です。
  他の読み手（NIST STEP File Analyzer等）での解釈は未検証として
  任意の未検証チェックで明示します。アセンブリ内部品へのPMIは
  `ap242.part_pmi: true`（[段6j](#段6j-アセンブリ内部品のpmi往復)）を明示宣言した場合に
  往復照合します（未宣言時は未検証）。
- 正常例は `examples/mounting_bracket_pmi.json`、
  `examples/round_flange.json`、`examples/stepped_shaft.json`、壊した例は
  `examples/invalid_pmi_unknown_key.json`（未知キー）と
  `examples/invalid_pmi_no_step.json`（step書き出し宣言なし）です。

## 5. アセンブリ仕様（段5c、ADR 0006 決定2・3・4）

アセンブリ仕様は部品仕様と別の JSON ファイルで、
`schema: "sumitsubo-assembly-v1"` を持ちます。正常例は
`examples/sensor_mount_assembly.json`（平板パネルの上に L 字ブラケットを
置き、keepout箱を宣言した2部品アセンブリ）です。

```json
{
  "schema": "sumitsubo-assembly-v1",
  "name": "sensor_mount", "version": "0.1.0",
  "units": { "length": "mm", "angle": "deg" },
  "parts": [
    { "instance": "cover",
      "spec": { "path": "cover_plate.json", "name": "cover_plate",
                "version": "0.1.0", "sha256": "<部品仕様ファイルのSHA-256>" },
      "placement": { "translation_mm": [0, 0, 0],
                     "rotation": { "axis": [0, 0, 1], "angle_deg": 0 } } }
  ],
  "external": [
    { "instance": "existing_duct",
      "step": { "path": "duct.step", "sha256": "<外部STEPのSHA-256>" },
      "placement": { "translation_mm": [150, 0, 0],
                     "rotation": { "axis": [0, 0, 1], "angle_deg": 0 } } }
  ],
  "keepout_boxes": [
    { "instance": "keepout_zone",
      "box_mm": { "min_mm": [0, 0, 40], "max_mm": [120, 80, 60] } }
  ],
  "interference": {
    "min_gap_mm": 1.0,
    "contact_allowed": [
      { "pair": ["cover", "bracket"], "min_contact_area_mm2": 1000,
        "contact_normal": [0, 0, 1], "contact_normal_tol_deg": 1 }
    ],
    "pair_overrides": [
      { "pair": ["bracket", "keepout_zone"], "min_gap_mm": 5.0 }
    ]
  },
  "constraints": [
    { "id": "bracket_on_cover", "kind": "face_contact",
      "a": "cover", "b": "bracket", "tol_mm": 0.01 },
    { "id": "mount_hole_coaxial", "kind": "coaxial",
      "a": { "instance": "cover", "center_mm": [10, 10] },
      "b": { "instance": "bracket", "center_mm": [10, 10] },
      "tol_mm": 0.01, "tol_deg": 0.1 }
  ],
  "effects": {
    "reads": ["spec", "parts", "external_step"],
    "writes": [{ "format": "step", "dir": "out/" }],
    "network": "none", "machine_send": false
  }
}
```

規則:

- 部品インスタンスごとに部品仕様参照（パス、名前、版、SHA-256）と配置
  （平行移動と軸＋角度の回転。原点まわりの回転のあと平行移動）を持ちます。
  参照パスはアセンブリ仕様ファイルのあるフォルダからの相対パスで、
  絶対パスとシンボリックリンクは受け付けません。参照先のハッシュ不一致・
  名前／版の不一致は生成前に理由付きで弾きます。部品仕様は部品ごとに
  段1検査も行います。部品が材料カタログを参照する場合は、アセンブリ仕様の
  `effects.reads` にも `"materials"` の宣言が必要です。
- 部品間干渉は全部品対（外部STEP・keepout箱を含む）で実形状判定します。
  規定は「干渉なし、かつ最小すきま `min_gap_mm` 以上」です。対ごとの
  上書き（`pair_overrides`）と接触許可対（`contact_allowed`）を明示宣言
  でき、許可されていない対の接触（距離0・交差体積0）は不合格です。
  同じ対に接触許可と上書きの両方は宣言できません（曖昧なため段1で弾く）。
  前段で外形箱の間隔が要求すきま以上の対を絞り（`--no-prune` で全対を
  詳細測定でき、結果が一致します）、詳細段で交差体積・最小距離・最近点を
  測り、対ごとに状態（干渉／接触／すきま不足／合格）と理由を返します
  （最初の1件で止めません）。
- 接触許可対の意味（ADR 0006 未決定事項5の決定、混合・明示任意）:
  最小すきま規定の例外として距離0を許すことを基本とし、宣言に
  `min_contact_area_mm2`（最小の平面接触面積）・`contact_normal` と
  `contact_normal_tol_deg`（期待する接触面法線。対の先頭インスタンス側の
  接触面の法線）を書いた場合は面積・向きまで検査します（書いたのに
  接触していない場合も不合格）。書かない場合は理由文に「接触面の向き・
  面積は未宣言のため検査していない」と明示します。接触許可対は対の配列
  （`["cover", "bracket"]`）だけでも宣言できます。
- 外部STEP keepout（`external`）はパスと SHA-256 を書き、
  `effects.reads` への `"external_step"` 宣言が必須です。未宣言の
  読み取りとハッシュ不一致は生成前に弾きます。外部形状と部品仕様の
  ハッシュは段4マニフェスト（`assembly.external_shapes`／
  `assembly.part_specs`）に入り、改変で検証が落ちます。
  `keepout_box_mm` の箱は `keepout_boxes` の `box_mm` として残り、
  干渉検査の相手になりますが、書き出すアセンブリ形状には含めません。
- 拘束は配置を求める入力ではなく、宣言配置が満たすべき検査です
  （拘束ソルバは持ちません）。`face_contact` は距離が `tol_mm` 以内で、
  干渉が無く、向かい合う平面の重なり（許容差内の近接では射影した
  重なり面積）があることを検査します。点・辺での近接は不合格です。
  `coaxial` は部品ローカル穴中心 `center_mm`（[x, y]、軸はローカル z 方向）
  で指す穴軸どうしの距離と角度が `tol_mm`／`tol_deg` 以内であることを
  検査します。
- 効果境界: 読み取りは `effects.reads` の宣言（`spec`／`parts`／
  `external_step`／`materials`）の範囲のみ、書き出しは宣言形式
  （`step`／`stl`）・宣言フォルダのみ、通信なし、`machine_send` は
  不可です。判定は `judge.sigil`（Sigil）、測定は `worker.py`
  （build123d 別プロセス）です。
- 出力 JSON には宣言仕様の写し `spec`、生成ファイル一覧 `files`、検査一覧
  `checks`（対ごとの `interference:<a>:<b>`、拘束ごとの
  `constraint:<id>` を含む）、`stage5c`／`overall`／`conformance`、
  アセンブリ測定の写し `assembly`（インスタンス・対・拘束）が入ります。
  部品単体の段2・段3適合はアセンブリ実行では再検証せず、
  `part_conformance: "unverified"` と表示します（`stage2`／`stage3` は
  null です）。部品仕様の幾何公差（段5d）は部品ごとの段1宣言検査までで、
  モデル上検査はアセンブリ実行では行わず、部品単体適合の未検証に含みます。

## 段6a: spacer・u_channel・標準締結部品参照（ADR 0007）

- `spacer`（切削）: 必須寸法 `outer_diameter`／`inner_diameter`／`length`。
  中心に貫通穴（`bore`）を1つ宣言し、径は `inner_diameter` と一致必須。
  `bolt_holes`・板厚・DXFは宣言できません。内径の上限が外径以上なら筒にならないため
  段1で弾きます。肉厚は（外径−測定内径）/2 で `wall_min_mm` と照合します。
  名前つき形状要素は `spacer.bottom`／`spacer.top`（平面）、`spacer.outer`（軸）。
- `u_channel`（板金、曲げ2か所）: 必須寸法 `length`／`bottom_width`／`wall_height`、
  板厚 `material.thickness_mm` 必須。曲げ半径は `l_bracket` と同じ規則・K係数の扱いです。
  曲げRは底の内幅の半分と壁高さ−板厚に収まる必要があり、収まらない場合は
  不合格と理由が返ります。DXF展開は幅 W+2H−4(R+t)+2A（A=円弧展開長）、
  曲げ線4本、穴位置の補正を式どおりに照合します。名前つき形状要素は
  `base.bottom/top`、`wall_a.outer/inner/top`、`wall_b.outer/inner/top`、`end.x0/x1`。
- アセンブリ仕様の `fasteners`: 締結部品は生成せず、`{instance, standard, designation,
  source, occupied: {kind: "bolt", shank_diameter_mm, shank_length_mm,
  head_diameter_mm, head_height_mm}, placement}` を宣言します。座標規約は
  座面中心が原点、頭部が+z、軸部が−z。占有形状は段5cの干渉検査の全対に加わり、
  接触は `contact_allowed` で明示した対だけ通ります。
  判定器は宣言と占有形状の測定値を `fastener_refs` で照合します。
  規格値そのもの（ISO 4762 M4x20 の寸法が正しいか）は検証せず、
  `fastener_standard_values` を毎回「未検証」（optional）で表示します。
  出典が無い場合は出典なしと明示します。ナット・ワッシャーは段6dを参照してください。

## 段6b 締結部品の隙間（ADR 0007）

アセンブリの `constraints` に検査する穴ごとに次の要素を追加します。

```json
{"id": "fit", "kind": "fastener_gap", "a": "bolt", "b": {"instance": "channel", "center_mm": [15, 20]}, "min_gap_mm": 0.2, "max_gap_mm": 0.3}
```

`id` は拘束内で一意、`a` は fasteners の bolt 名、`b.instance` は parts の部品名です。
`b.center_mm` は部品の holes[].centers_mm にあるローカル [x, y] を指定します。
部品のローカル z 軸に平行で中心が一致する内向き円筒面が一つ必要です。
上下限は必須の数値で、0 ≤ min_gap_mm ≤ max_gap_mm とします。

配置後の軸部と穴の軸が平行（逆向き可、角度差 0.000001° まで）で、
軸方向の重なりが 0.000001 mm を超える場合に限り、
最小片側隙間 gap_mm = 穴の実測半径 − 占有軸部の実測半径 − 軸間距離を検査します。
偏心はこの距離に反映し、傾きや重なり不足は不合格です。両端を含み、比較誤差は
0.000001 mm です。例の穴径 4.5 mm、軸径 4 mm なら同心で 0.25 mm、
偏心 0.1 mm で 0.15 mm となり後者は不足です。数値は例示用で規格値は未検証です。

contact_allowed でも独立に constraint:<id> で判定します。宣言が一件もなければ
fastener_gap は unverified（optional）です。未指定の穴、全長の貫通、ねじ山、
製造公差の組合せ、はめあい等級は検証しません。

## 段6c アセンブリのAP242往復

`sumitsubo-assembly-v1` の任意トップレベル項目 `"ap242": {}` は
空オブジェクトの存在自体が宣言です。部品単体の `pmi` とは独立です。
未知キー・別の型・`effects.writes` の `step` 欠落は段1で不合格です。
形式名は `step` のままで、`--format ap242` は使えません。
宣言なしのSTEPはAP214です。正常例は [assembly_ap242.json](../examples/assembly_ap242.json) です。

- `assembly_ap242` は実ファイルの FILE_SCHEMA と読み戻しの有無を検査します。
- 部品・外部STEPの製品名は `sumitsubo_` に JSON 配列
  `[instance, spec]` の UTF-8 バイト列の十六進表記を付けます。外部STEPの
  第2要素は null です。これは本ツールの符号化規約です。
  `ap242_ref:<instance>:<key>` は部品の path、name、version、sha256 を個別に照合します。
- `ap242_translation:<instance>` と `ap242_rotation:<instance>` は部品・外部STEPの
  読み戻し形状の配置を宣言と比較します。平行移動は各軸 0.001 mm、
  回転は単位四元数の各成分 0.000001 以内（全成分の符号反転を許容）を
  実装上の許容差とします。以上の不一致は総合不合格です。
- 締結部品とkeepout箱は占有検査専用です。締結部品の参照・配置は `{}` では往復せず、
  `fasteners:true`（[段6e](#段6e-締結部品のap242往復)）で任意に往復します。
  アセンブリ内部品のPMIは `part_pmi:true`（[段6j](#段6j-アセンブリ内部品のpmi往復)）で任意に往復します。
  締結部品の寸法PMIは段6kで宣言できます。注記自由文、図形PMIの往復は未検証です。
  書き出しと読み戻しは同じOCCTを使い、他の読み手での解釈は未検証です。
  これらの限界は任意の未検証チェックで示します。

## 段6e 締結部品のAP242往復

`"ap242": {"fasteners": true}` は、段6cの `ap242` 宣言に締結部品の往復を加えます。
段6j・6kのフラグも併用できます。各値は真偽値 `true` に限ります。未知キー・文字列や数値・`false`・
トップレベル `fasteners[]` が無い宣言は段1で不合格です。`{}` は段6cのままで
締結部品は書き出さず、`ap242_fasteners` は unverified です。AP214のSTEPでは
往復できず不合格です。正常例は [assembly_ap242_fasteners.json](../examples/assembly_ap242_fasteners.json) です。

- 書き出すのは規格品ではなく、宣言した占有形状（ボルトは頭部と軸部の円柱、ナット・
  ワッシャーは中空円筒）に宣言配置を与えた製品です。標準値や出典は作りません
  （出典なしは「出典なし」のまま書きます）。
- 製品名は `sumitsubo_f_` に JSON 配列 `[instance, {standard, designation, source, occupied}]`
  の UTF-8 バイト列の十六進表記を付けます。部品の `sumitsubo_` ＋十六進とは `f_` で
  区別でき、衝突しません。本ツールの符号化規約です。
- 段5cの往復・干渉・6b・6dの測定は部品と外部STEPだけを対象にし、締結部品の書き出しで
  結果が変わりません。
- 項目別の判定（不一致は総合不合格、読み戻せないものは「欠落」）:
  `ap242_fastener_ref:<instance>:<key>`（standard・designation・source）、
  `ap242_fastener_occupied:<instance>`（種別・寸法・未知キー・型違い）、
  `ap242_fastener_shape:<instance>`（読み戻した実形状の体積0.01 mm³、局所座標外形0.001 mm、
  局所原点規約の座標範囲＝x・y は原点中心、z はボルトが[−軸長, 頭部高さ]・ナット/ワッシャーが[0, 厚さ]を0.001 mm、
  ソリッド数1、読み戻した形状が有効（is_valid）。形状だけが局所でずれていたり無効なBRepなら不合格）、`ap242_fastener_translation:<instance>`（各軸0.001 mm）、
  `ap242_fastener_rotation:<instance>`（四元数0.000001、符号反転は許容）。
  宣言にあって読み戻しに無い締結部品、読み戻しに余分な締結部品は `ap242_fasteners` が不合格です。
- `ap242_fastener_unwritten`（unverified, optional）は、締結部品のPMI（段6kの宣言寸法を除く）・ねじ山・座面・
  六角面・他の読み手での解釈が書き出し・測定の対象外であることを示します。
  `fastener_standard_values`（規格値の正しさ）も未検証のままです。

## 段6f 幾何公差の種類拡張

`geometric_tolerances[]` の `kind` に `straightness`（真直度）・`circularity`（真円度）・
`cylindricity`（円筒度）を加えます。形は既存と同じ `{id, kind, feature, value_mm}` で、
正常例は [stepped_shaft_form_tolerances.json](../examples/stepped_shaft_form_tolerances.json) です。

- 形状公差なのでデータムは宣言できません（`datums` を書くと段1と判定で理由付きの不合格）。
  `zone` も宣言できません。`value_mm` は正の数値です。
- 付着先は円筒形状の名前つき形状要素（`hole:<穴id>`・`shaft:<段id>`・`flange.outer`・
  `spacer.outer`）に限ります。平面（`shaft.face0` など）や存在しない要素は理由付きで不合格です。
- 段1の宣言検査と判定のモデル上検査（`geometric_tolerance:<id>`）は既存5種と同じ形です。
  判定は測定した形状要素が円筒（穴群）であることと、円筒の軸が実形状から特定できることを確かめます。
  宣言の写しは結果JSONの `geometric_tolerances` に含まれます。
- `pmi` 宣言があるとき（AP242）は、STEPの `STRAIGHTNESS_TOLERANCE`・`ROUNDNESS_TOLERANCE`・
  `CYLINDRICITY_TOLERANCE` として書き出して読み戻し、`pmi_geometric_tolerance:<id>` が
  種類・値・公差域・データム参照・付着面を照合します（改変STEPは不合格）。`pmi` が無ければ
  AP214のままで、PMIは書かず、モデル上検査だけを行います。
- 現物が公差内かは製造後検査の領域で、`geometric_tolerance_physical`（unverified, optional）が
  引き続き未検証と示します。

## 段6g 幾何公差の種類拡張2

`geometric_tolerances[]` の `kind` に `angularity`（傾斜度）・`symmetry`（対称度）・
`circular_runout`（円周振れ）・`total_runout`（全振れ）を加えます。形は
`{id, kind, feature, value_mm, datums}` で、傾斜度だけ理論角度 `angle_deg`（度）が加わります。
正常例は [round_flange_orientation_runout.json](../examples/round_flange_orientation_runout.json) です。

```json
{"id":"top_angularity","kind":"angularity","feature":"flange.top","value_mm":0.1,"angle_deg":90,"datums":["B"]}
{"id":"bolt_symmetry","kind":"symmetry","feature":"hole:bolt_holes","value_mm":0.2,"datums":["B"]}
{"id":"outer_circular_runout","kind":"circular_runout","feature":"flange.outer","value_mm":0.05,"datums":["B"]}
{"id":"outer_total_runout","kind":"total_runout","feature":"flange.outer","value_mm":0.08,"datums":["B"]}
```

- 4種ともデータムがちょうど1つ必要です。`zone` は宣言できません。`value_mm` は正の数値です。
- `angle_deg` は傾斜度にだけ必須で、0 より大きく 90 以下の数値です（他の種類に書くと不合格）。
  角度は付着先とデータムのなす鋭角で、面どうし・軸どうしは法線どうし・軸どうしの角度、
  面と軸は軸と面のなす角です。
- 傾斜度の付着先は平面または円筒形状、データムは平面または軸要素（`hole:<穴id>`・`shaft:<段id>`・
  `flange.outer`・`spacer.outer`）です。対称度・円周振れ・全振れの付着先は円筒形状、データムは
  軸要素に限ります（平面などは理由付きで不合格）。対称度の中心面データムは、中心面を宣言できる
  名前つき形状要素が現在の型に無いため未対応です。
- 判定のモデル上検査（`geometric_tolerance:<id>`）は公称形状との整合を見ます。傾斜度は測定した
  付着先とデータムの公称の角度が `angle_deg` と一致すること、対称度は付着先の穴軸群がデータム軸と
  平行で、各軸にデータム軸について反対側の同位置の軸が対になること（点対称。軸がデータム軸上なら自身と
  対）、円周振れ・全振れは付着先の軸がデータム軸と同軸であることです。対称度の位置は軸が z 軸に平行な
  円筒（現在の全部品型）の xy 座標で比べます。宣言の写し（`angle_deg` を含む）は結果JSONの
  `geometric_tolerances` に入ります。
- `pmi` 宣言があるとき（AP242）は、STEPの `ANGULARITY_TOLERANCE`・`SYMMETRY_TOLERANCE`・
  `CIRCULAR_RUNOUT_TOLERANCE`・`TOTAL_RUNOUT_TOLERANCE` として書き出して読み戻し、
  `pmi_geometric_tolerance:<id>` が種類・値・公差域・データム参照・付着面を照合します
  （改変STEPは不合格）。**`angle_deg` はOCCTの幾何公差オブジェクトに保持欄が無くSTEPに書けない**ため、
  `pmi_theoretical_angle:<id>`（unverified, optional）がPMI照合の対象外で未検証と示します。
  `pmi` が無ければAP214のままで、モデル上検査だけを行います。
- 現物が公差内かは製造後検査の領域で、`geometric_tolerance_physical`（unverified, optional）が
  引き続き未検証と示します。

## 段6h 輪郭度と理論寸法

`geometric_tolerances[]` の例（値は試験用）です。

```json
{"id":"outer_line","kind":"profile_of_line","feature":"flange.outer",
 "theoretical_feature":"flange.outer","value_mm":0.05}
```

- 線の輪郭度 `profile_of_line` と面の輪郭度 `profile_of_surface` は、名前つきの平面または
  円筒面（穴群・段・外周）に付けます。線も対象面を指定し、個別の断面線は指定しません。
- 両種に限り `theoretical_feature` が必須です。`feature` と同じ文字列で、その要素を定める
  公称寸法一式を参照します。別の要素、数値の上書き、`zone`、`angle_deg` は指定できません。
- `datums` は省略、空配列、または付着先と異なる平面・軸を指す定義済みデータム1件の配列です。
  正の `value_mm` と重複禁止は既存の幾何公差と共通です。
- モデル上では読み戻した形状要素の名前と種類を照合します。`pmi` があれば AP242 で種類・値・
  付着面・データム参照を照合し、独立した理論形状参照の往復は `pmi_theoretical_feature:<id>`
  で未検証とします。省略時は AP214 です。公差域は解釈せず、現物の適否は
  `geometric_tolerance_physical` で未検証とします。

## 段6d ナットとワッシャー

`fasteners[]` は段6aと同じく、一意な `instance`、規格名 `standard`、呼び
`designation`、出典 `source`（いずれも空でない文字列）、`occupied` と
`placement` が必須です。出典が無ければ「出典なし」と明記します。
次は試験用の占有形状で、寸法は規格値ではありません。

```json
{"kind":"washer","outer_diameter_mm":12,"inner_diameter_mm":4.5,"thickness_mm":1}
```

`nut` も同じ3寸法が必須です。単位は mm、すべて正の数値で外径は内径を超えること。
文字列・真偽値、未知のキーや種別、他種別の寸法の混在（例としてナットへの
`shank_length_mm`）は不合格です。種別は `bolt`、`nut`、`washer` に限ります。
局所原点は中空円筒の底面中心、穴は z 軸に沿う貫通穴、上面は z = `thickness_mm`。
通常の `placement` で回転後に平行移動し、段5cの全対測定に含めます。
接触は `contact_allowed` の明示対だけ許し、交差は許しません。`fastener_gap` の
対象は引き続きボルト軸のみです。

`occupied:<instance>:<寸法名>` は配置前の円筒面から測った外径・内径と外形箱の厚さを
各宣言値と照合します（絶対差 0.000001 mm 以下）。測定時の指定も照合し、
欠落・不一致なら `fastener_refs` も不合格です。規格値は `fastener_standard_values`
で毎回未検証（optional）と表示します。締結部品は生成せず、六角面・ねじ山・座面詳細、
PMI、参照・配置のSTEP往復は未検証です。

## 段6j アセンブリ内部品のPMI往復

`"ap242": {"part_pmi": true}` は、段6cの `ap242` 宣言にアセンブリ内部品（`parts[]`）の
意味的PMI往復を加えます（`"ap242": {"fasteners": true, "part_pmi": true}` のように段6eと併用可）。
値は真偽値 `true` に限り、未知キー・`false`・型違い・`effects.writes` の `step` 欠落は段1で不合格です。
`{}` や `{"fasteners": true}` のままでは従来どおり内部品PMIは書き出さず、段6c/6eの既存結果を変えません。
AP214のSTEPでは往復できず不合格です。正常例は [assembly_ap242_part_pmi.json](../examples/assembly_ap242_part_pmi.json) です。

- 対象は `parts[]` の全部品インスタンスです（外部STEP・締結部品・keepout箱は対象外）。
  部品仕様側に `"pmi"` キーが無くても、その部品仕様が持つ宣言寸法・板厚・穴径・段径/段長さ・
  データム・幾何公差・材料名と密度（カタログ解決値を含む）・検証特性（体積・重心）のうち、
  段5e〜6hで部品単体として書き出し・照合できている範囲を AP242 へ書き出して読み戻し照合します。
- OCCT 8.0.1.1 では同一STEP内の別部品間で同名データム（例: 2部品とも `A`）が 1 件に統合される
  実測のため、アセンブリ内部品PMIの書き出しではデータム識別子を `<instance>:<datum_id>` とし、
  読み戻し時に付着面の所有者インスタンスと接頭辞の一致を確かめて照合します（本ツールの独自規約）。
- 項目別の判定（`scope=stage6j`、必須検査として総合判定に反映。部品インスタンス `<instance>` ごとに識別）:
  - `ap242_part_pmi:<instance>:dimension:<dim_id>`（宣言寸法・板厚。付着面対応無しは `unverified`）
  - `ap242_part_pmi:<instance>:hole_diameter:<hole_id>`（穴径）
  - `ap242_part_pmi:<instance>:step_diameter:<step_id>` / `ap242_part_pmi:<instance>:step_length:<step_id>`（段付きシャフト）
  - `ap242_part_pmi:<instance>:datum:<datum_id>`（データムの名前・付着面）
  - `ap242_part_pmi:<instance>:geometric_tolerance:<geo_id>`（種類・値・公差域・データム参照・付着面）
  - `ap242_part_pmi:<instance>:item_counts`（部品ごとのPMI項目数。余剰・欠落を検出）
  - `ap242_part_pmi:<instance>:material`（材料名と密度。密度未宣言時は `unverified` で0代用しない）
  - `ap242_part_pmi:<instance>:validation_properties`（部品ローカル形状の体積・重心）
  - `ap242_part_pmi_tolerance_sign`（STEPテキストの `TOLERANCE_VALUE` 符号照合）
  - `ap242_part_pmi`（総括。欠落・余剰・所属不明・不一致があれば `fail`、書けない項目があれば `unverified`）
- 書けない項目・未検証範囲の明示:
  - 部品仕様に `pmi.notes`（注記自由文）または `pmi.graphical: true`（図形PMI要求）がある場合は、
    それぞれ `ap242_part_pmi:<instance>:notes` / `ap242_part_pmi:<instance>:graphical`（`unverified`, `stage6j`）
    となり、総合判定も `unverified` になります（合格と偽りません）。
  - 傾斜度の理論角度（`ap242_part_pmi:<instance>:theoretical_angle:<id>`）、輪郭度の理論形状参照
    （`ap242_part_pmi:<instance>:theoretical_feature:<id>`）、図形PMI未出力（`ap242_part_pmi_graphical`）、
    他の読み手での解釈未検証とデータム名独自規約（`ap242_part_pmi_other_readers`）は
    `unverified`（`optional`）で明示します。締結部品の寸法PMIには別途、段6kの宣言が必要です。



## 段6k 締結部品の寸法PMI往復

[正常例](../examples/assembly_ap242_fastener_pmi.json) のように
`"ap242": {"fasteners": true, "fastener_pmi": true}` と宣言します。
`fastener_pmi` は真偽値の `true` のみ有効です。段6eの `fasteners:true`、空でない
`fasteners[]`、`effects.writes` の `step` が必要です。`part_pmi:true` と併用できます。
`fastener_pmi` 省略時は従来どおりで、段6kの検査を追加しません。

| occupied.kind | 円筒面の直径 | 平面間の距離 |
|---|---|---|
| bolt | `head_diameter_mm`、`shank_diameter_mm` | `head_height_mm`、`shank_length_mm` |
| nut / washer | `outer_diameter_mm`、`inner_diameter_mm` | `thickness_mm` |

公差を補わず `occupied` の公称値を使います。読み戻した寸法の参照先からインスタンスと面を特定し、
`ap242_fastener_pmi:<instance>:<項目名>` で宣言と照合します（差の絶対値が 0.000001 mm 以内）。
項目別検査と総括 `ap242_fastener_pmi` は `scope=stage6k` の必須検査です。
欠落・余剰・重複・所属不明・値ずれは不合格です。頭部径と軸径が等しいボルトでは
融合後に境界面が残らず、4項目を分けて付着できないため、各項目と総括を `unverified` とします。

出典なしはそのまま扱います。ねじ山・座面詳細・六角面・規格値の正しさ・注記自由文・図形PMI・
他の読み手での解釈は `ap242_fastener_unwritten`（`optional`）で未検証と明示します。
