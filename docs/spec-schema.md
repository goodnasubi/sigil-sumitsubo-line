# 設計仕様スキーマ案（段0）

[ADR 0001](decisions/0001-sumitsubo-scope-and-spec-schema.md) 決定 2 の具体案です。
**構文は未決定です。** 本書の宣言例は項目のイメージであり、DSL の構文として
確定したものではありません。構文は段1の実測で決めます。

## 1. 項目表

単位は原則 mm（長さ）、g（質量）、g/cm³（密度）とし、項目ごとに明記します。
単位の混在は仕様チェッカが弾きます。

| 項目 | 必須／任意 | 単位・型 | 内容 |
|---|---|---|---|
| `name` | 必須 | 文字列 | 部品名 |
| `version` | 必須 | 文字列 | 仕様の版。仕様を変えたら版も変える |
| `material.name` | 必須 | 文字列 | 材質（例: aluminum_5052） |
| `material.thickness` | 板金では必須 | mm ±公差 | 板厚 |
| `material.density` | 任意 | g/cm³ | 質量算出用。未指定なら質量検査は未検証 |
| `mass_max` | 任意 | g | 質量の上限 |
| `envelope` | 必須 | mm（3軸） | 外形が収まる上限の箱 |
| `dimensions` | 必須 | mm ±公差 の一覧 | 主要寸法（長さ、幅、曲げ位置等） |
| `holes` | 任意 | mm ±公差 の一覧 | 穴径、個数、位置、位置公差、端部距離の下限 |
| `clearance.keepout` | 任意 | 領域の参照 | 隣接部品の占有領域。干渉してはならない |
| `clearance.min_gap` | keepout 指定時は必須 | mm | 最小すきま |
| `manufacturing.process` | 必須 | 列挙 | 工法（sheet_metal／machining／3d_print 等） |
| `manufacturing.rules` | 任意 | mm 等の一覧 | 最小肉厚、最小穴径、曲げ半径の下限、最小フランジ等 |
| `effects` | 必須 | 列挙の一覧 | 読み取り元、書き出し先と形式、通信の有無 |

規則:

- 必須項目の欠落、公差が寸法以上、材料未指定、効果未宣言は
  仕様チェッカが理由付きで弾く（段1）。
- 任意項目が無い場合、それに依存する検査は「未検証」と表示し、
  合格と偽らない（ADR 0001 決定 3）。例: `material.density` が無ければ
  質量検査は未検証、`clearance.keepout` が無ければ干渉検査は未検証。

## 2. 公差の表し方

- 寸法は「基準値 ±公差」で書く（例: `3.0mm ±0.1mm`）。
  上下で異なる場合は「基準値 +上限偏差 / −下限偏差」で書く
  （例: `80mm +0.0mm / -0.5mm`）。
- 上限・下限だけが意味を持つ項目は不等式で書く
  （例: 外形は `80mm × 40mm × 30mm 以内`、端部距離は `6mm 以上`）。
- 公差は正の値でなければならない。公差が基準値以上になる宣言は矛盾として弾く。
- 幾何公差（直角度、平行度等）の表し方は段3以降で検討する（未決定）。

## 3. 宣言例（板金ブラケット、構文は未決定のイメージ）

```text
part mounting_bracket {
  name: "mounting_bracket"
  version: "0.1.0"
  material: aluminum_5052, thickness: 3.0mm ±0.1mm, density: 2.68g/cm3
  mass_max: 60g
  envelope: 80mm × 40mm × 30mm 以内
  holes: 4 × φ4.5mm, 位置公差 ±0.2mm, 端部距離 6mm 以上
  bend: 内側半径 3mm 以上（板厚以上）
  clearance: 隣接部品 keepout と干渉しないこと（最小すきま 1.0mm）
  manufacturing: sheet_metal（板金曲げで作れること、最小穴径・最小フランジを満たすこと）
  effects: [read_spec, write_step, write_stl]   // 通信・任意ファイル操作は宣言しない
}
```

## 4. 機械可読な仕様一覧（JSON）の項目案

仕様チェッカ（段1）は、仕様を次の形の JSON で出す想定です。
人間がレビューする一覧と、検査器が照合する宣言は、同じ JSON を正とする。

```json
{
  "name": "mounting_bracket",
  "version": "0.1.0",
  "units": { "length": "mm", "mass": "g", "density": "g/cm3" },
  "material": {
    "name": "aluminum_5052",
    "thickness_mm": { "nominal": 3.0, "tol_plus": 0.1, "tol_minus": 0.1 },
    "density_g_cm3": 2.68
  },
  "mass_max_g": 60,
  "envelope_mm": { "x_max": 80, "y_max": 40, "z_max": 30 },
  "dimensions": [
    { "id": "flange_length", "nominal_mm": 80, "tol_plus_mm": 0.0, "tol_minus_mm": 0.5 }
  ],
  "holes": [
    { "id": "mount_holes", "count": 4, "diameter_mm": 4.5,
      "position_tol_mm": 0.2, "edge_distance_min_mm": 6 }
  ],
  "clearance": { "keepout_ref": "adjacent_part", "min_gap_mm": 1.0 },
  "manufacturing": {
    "process": "sheet_metal",
    "rules": { "bend_radius_min_mm": 3.0 }
  },
  "effects": ["read_spec", "write_step", "write_stl"]
}
```

検査結果（段2以降）も JSON で出し、項目ごとに
`pass`（合格）／`fail`（不合格）／`unverified`（未検証）と、
測定値・宣言値・判定理由を含める想定です。項目の詳細は段2で固定します。
