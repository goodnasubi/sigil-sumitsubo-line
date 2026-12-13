# ADR 0007: 段6の小段分けと段6a・6b（部品型・締結部品参照・隙間検査）

- 日付: 2026-12-13
- 状態: 草案。段6a（Issue #29）・6b（Issue #31）で実装。段6の後続小段は未決定。
- 背景: 段5で5部品型（l_bracket・flat_panel・round_flange・stepped_shaft ほか）と
  アセンブリ干渉検査、AP242 PMIが完了した。次の需要は、スペーサ・コの字チャンネルの
  追加と、ボルトなど標準締結部品を「生成せず参照する」宣言である。

## 決定

### 決定 1: 段6の小段分け

- 6a: `spacer`（切削）、`u_channel`（板金・曲げ2か所）、標準締結部品参照（本ADR）。
- 6b: 締結部品の隙間（穴とのはめあい）検査。
- 後続候補（未着手・別Issue）: アセンブリ全体のAP242往復、ナット・ワッシャー等の
  種別追加。順序は未決定。

### 決定 2: 標準締結部品は生成せず、規格・呼び・出典・占有形状を宣言する

`fasteners` の各要素は `instance`・`standard`・`designation`・`source`・
`occupied`・`placement` を持つ。規格値を持ち込まない（捏造しない）。出典が
無いときは「出典なし」と宣言し、判定器は規格値の正しさを
`fastener_standard_values`（未検証・optional）として毎回明示する。
占有形状は `bolt` のみ（頭部円柱＋軸部円柱）。座標規約は座面中心を原点、
頭部+z、軸部−z。占有形状は段5cの全対測定に加え、接触は contact_allowed の
明示対だけ許す。

### 決定 3: 部品型の寸法id・名前つき形状要素・DXF式

spacer: `outer_diameter`/`inner_diameter`/`length`、要素 `spacer.bottom/top/outer`。
u_channel: `length`/`bottom_width`/`wall_height`、要素 `base.*`・`wall_a.*`・`wall_b.*`・
`end.x0/x1`。DXF展開幅は W+2H−4(R+t)+2A（R=0 のとき W+2H−2t）。

### 決定 4: 接触許可と独立した fastener_gap（段6b）

頭部の座面接触を許すと段5cの部品間最小距離では軸部の隙間を確認できない。
そこで constraints に [fastener_gap](../spec-schema.md#段6b-締結部品の隙間adr-0007)
を追加し、a に bolt、b に相手部品と穴中心、min_gap_mm と max_gap_mm に
設計上の許容範囲を指定する。偏心による局所的な隙間不足を検出するため、
穴半径から軸半径と軸間距離を引いた最小片側距離を採用する。
worker が占有軸部と穴の円筒面を測定し、judge が軸の傾き・軸方向の重なり不足・
範囲外を不合格にする。既存の効果・権限は変更しない。

## 既知の限界（未検証範囲）

- 規格値（ISO 4762 等の寸法）の正しさは検証しない。
- 隙間は宣言した穴のみ検査し、未宣言なら unverified（optional）。はめあい等級・全長貫通は未検証。
- 締結部品・アセンブリのPMIは未検証。`bolt` 以外の種別は未対応。
- u_channel のフランジ最小値は外形箱による近似。
- 6bの範囲外の後続小段は未決定。
