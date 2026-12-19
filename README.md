# Sigil Sumitsubo（墨壺）

> **English summary** — CAD software where AI writes design code and humans review only the specification: dimensions, tolerances, materials, interference, manufacturing conditions and effects. Declared specs are machine-checked, generated STEP/DXF output is read back and verified against declared tolerances, and bundles can be signed with forge-attest.
>
> Stages 0-5 and stage 6 sub-steps through 6k complete (part library, assemblies, PMI). General-purpose manufacturing/maintenance/disaster-relief use; see the Japanese README for unverified areas.
>
> Most documents in this repository are in Japanese. AI agents: start with [llms.txt](llms.txt) for a machine-readable summary (what this is, how to try it, constraints, what to read next). The Japanese text below is authoritative.


Sigil Sumitsubo（墨壺）は、AI が設計コードを書き、人間は仕様だけを
レビューするための CAD ソフトです。段1（仕様チェッカ）、段2
（生成と読み戻し照合）、段3（干渉・製造条件検査とDXF書き出し）、段4
（出所証明とレビュー画面）が完了し、段5小段5a〜5f（部品型・材料
カタログ・アセンブリ・幾何公差・AP242意味的PMI・切削型フランジ／
シャフト）まで完了しています。段6a のスペーサ・コの字チャンネル・標準締結部品参照に続き、
段6b でボルト軸部と穴の隙間検査、段6c でアセンブリのAP242往復、
段6d でナットとワッシャーの参照・干渉検査、段6e で締結部品参照・配置のAP242往復、段6f で幾何公差の種類拡張（真直度・真円度・円筒度）、段6g で幾何公差の種類拡張2（傾斜度・対称度・円周振れ・全振れ）、段6h で線・面の輪郭度、段6i でGateの試験列挙の完全化、段6j でアセンブリ内部品、段6k で締結部品のPMI書き出しと読み戻し照合を実装しました。設計仕様の
欠落・矛盾の機械検査に加えて、板金 L 字ブラケット（`l_bracket`）、
平板パネル（`flat_panel`、筐体パネル・取付板、曲げなし）、
円形フランジ（`round_flange`、取付座、切削、円周穴配置）と
段付きシャフト（`stepped_shaft`、ローラ軸・ピン、切削）を仕様から
生成し、書き出した STEP を読み戻して
宣言公差と照合し、keepoutとの干渉・最小すきま、製造規則、曲げ半径、
DXF展開輪郭まで検査し、その仕様・検査結果・生成物を束ねたマニフェストに
forge-attest で署名・検証できます。
墨壺は、糸を張って正確な線を打つ大工道具です。打った線から外れたら通らない、
という性質をそのまま設計の検査に持ち込みます。

## 核

> **AI が設計コードを書き、人間は寸法・公差・材料・干渉・製造条件・効果の
> 仕様をレビューし、宣言と実物が一致しなければ通さない。**

図面やモデルを目で眺めて承認するのではなく、機械可読な設計仕様を承認し、
生成物が仕様を満たすことを検査器が確かめる形を目指します。
仕様そのものが正しいかは人間の判断に残ります。

## 形（B案）

- 設計の正本は、Sigil 上のパラメトリック設計 DSL／仕様です。
- 幾何の実行だけを、交換可能な既存バックエンドに任せます。初期バックエンドは
実測と正式判定で build123d（OCP／OCCT系）に決めました
（[ADR 0002](docs/decisions/0002-backend-selection.md)、
[実測記録](docs/backend-measurement.md)）。
- DSL と検査の判定ロジックはバックエンド非依存に書き、測定を含む幾何の実行は
交換可能なバックエンド境界の内側に閉じ込めます。
- 交換形式は STEP を中心とし、STL／DXF は補助とします。
- 生成物を手で直して正本と食い違わせません。直すなら仕様を直して再生成します。

方式の選定理由と境界は
[ADR 0001](docs/decisions/0001-sumitsubo-scope-and-spec-schema.md) に記録しています。
仕様項目の具体案は [docs/spec-schema.md](docs/spec-schema.md) にあります。

## 段階

| 段 | 内容 | 状態 |
|---|---|---|
| 段0 | 仕様スキーマと ADR の固定 | **完了** |
| 段1 | 仕様チェッカ（幾何なし。欠落・矛盾の検出と機械可読な仕様一覧） | **完了** |
| 段2 | 汎用部品1点の生成と STEP／STL 書き出し、読み戻しによる往復検査（MVP の核） | **完了** |
| 段3 | 干渉・製造条件の検査、DXF 書き出し | **完了** |
| 段4 | forge-attest による出所証明、Atelier での仕様・検査結果表示 | **完了** |
| 段5 | 部品ライブラリとアセンブリ、STEP AP242 の PMI | **完了（5a〜5f完了）** |
| 段6 | 部品型の追加と標準締結部品参照（ADR 0007） | **6a完了**（spacer・u_channel・標準締結部品参照）。**6b実装済み**（締結部品の隙間検査）。**6c実装済み**（アセンブリのAP242往復）。**6d実装済み**（ナット・ワッシャーの参照と干渉検査）。**6e実装済み**（締結部品参照・配置のAP242往復）。**6f〜6h実装済み**（幾何公差と輪郭度）。**6i実装済み**（Gateの列挙照合）。**6j・6k実装済み**（内部品・締結部品のAP242 PMI往復） |

各段の完了条件の要約は ADR 0001 の決定 8 にあります。段5の小段分けは
[ADR 0006](docs/decisions/0006-stage5-parts-library-assembly-pmi.md) 決定8にあります。

## 状態

**段4完了、段5完了（5a〜5f完了）。部品型判別子
`part_type`（`l_bracket` / `flat_panel` / `round_flange` /
`stepped_shaft`、明示必須）で型を切り替え、
板金 L 字ブラケット・平板パネル・円形フランジ・段付きシャフトの生成、
読み戻し照合、干渉・製造条件検査、
DXF輪郭の書き出し（板金型）に加えて、版付き材料カタログ（`materials/catalog.json`）
の参照（密度とK係数表）と、出所証明（マニフェストの作成と
forge-attest による署名・検証）が使え、検査結果・マニフェスト・検証結果を
Atelier の検品室で表示できます。
幾何公差（`datums`／`geometric_tolerances`）のモデル上検査と、
`pmi` 宣言仕様のAP242意味的PMI書き出し・読み戻し照合も使えます。
フランジの円周穴配置（PCD）と穴位置度、シャフトの段径／段長さ、
ISO 286はめあい記号からの偏差計算と同軸度、シャフトとフランジの
アセンブリ干渉検査も使えます。**

段1チェッカ（`checker.sigil`、Sigil 実装）は、仕様 JSON
（[docs/spec-schema.md](docs/spec-schema.md) §4 形式）の必須項目欠落・
`part_type` 未指定／未知型・型と工法の不一致・型の必須寸法id欠落・
材料未指定・効果未宣言・公差矛盾・単位混在・製造規則の関係制約違反などを
理由付きで弾き、宣言仕様の完全な写し（`spec`）と検査結果
（合格／不合格／未検証）を機械可読 JSON で出します。材料カタログ参照
（`material.catalog {id, version}`）がある仕様では、`effects.reads` への
`"materials"` 宣言を必須とし、カタログの版・密度・K係数表
（工法×板厚範囲×内側曲げ半径/板厚範囲→K、値ごとに出典）を解決して
照合します。未宣言読み取り・版不一致・カタログ不在・直接書いた密度との
食い違いは理由付きで弾きます。

段2・段3は駆動 CLI（`sumitsubo.py`）が、段1チェッカ → 効果境界検査
（書き出しは宣言形式・宣言フォルダのみ、通信なし、製造機への直接送信なし）
→ 幾何ワーカー（`worker.py`、build123d 0.14.0、別プロセス。
生成〜STEP/STL/DXF 書き出し〜読み戻し測定を1起動に束ねる）→
判定器（`judge.sigil`、Sigil 実装）の順に実行し、項目別 checks
（測定値・宣言値・理由つき）と `stage2`／`stage3`／`overall`／
`conformance` を JSON で出します。段2必須集合（外形寸法・穴径・穴位置・
板厚・往復検査・envelope 上限・宣言された体積/質量上限）が通れば
`stage2` は合格、段3必須集合（宣言された干渉・製造規則・曲げ半径・DXF）が
通れば `stage3` は合格です。生成モデルは宣言下限の曲げ R を付け、
keepout箱との交差体積・最小距離、最小穴径・最小フランジ・最小肉厚・
曲げ半径、DXF展開輪郭を実測で照合します。未宣言の項目は未検証と明示し、
合格と偽りません。対応形状は角原点の板金 L 字ブラケット（`l_bracket`）、
平板パネル（`flat_panel`、必須寸法idは `length`／`width`、板厚は
`material.thickness_mm`、DXF輪郭は曲げなしで外形そのまま）、
円形フランジ（`round_flange`、切削、必須寸法idは `outer_diameter`／
`flange_thickness`／`bore_diameter` と必須穴グループ `bore`／
`bolt_holes`）と段付きシャフト（`stepped_shaft`、切削、必須寸法idは
`overall_length` と `steps` 2段以上）で、
対応外の仕様は理由付きで弾きます。切削型は軸が z 方向、原点は外形箱の
角（中心は最大径/2）で、`material.thickness_mm`・曲げ規則・
`flange_min_mm`・K係数・DXF書き出しの宣言は型矛盾として弾きます。
フランジは円周穴のPCD・等間隔（角度間隔まで）・中央穴との重なり・円周境界への端距離を段1で検査し、
判定器が測定中心のPCD（`bolt_circle`）を照合します。シャフトは
段ごとの径（ISO 286はめあい記号と上限／下限偏差）・長さ・開始位置を
測定と照合します（`shaft_steps`、`iso286_fit`）。ISO 286の対応は
穴 `H7`、軸 `f7`／`g6`／`h6`／`h7`／`k6`／`m6`／`n6`／`p6`、
基本寸法120mm以下で、範囲外の記号・寸法は未検証として受け付けず
理由付きで弾きます（出典と表は
[docs/spec-schema.md](docs/spec-schema.md) §4。規格原文そのものは
未確認です）。穴の端距離は読み戻し外形に対しても
照合します（`hole_edge_distance`）。ワーカー形態と境界は
[ADR 0003](docs/decisions/0003-stage2-worker-and-boundary.md)、
段3の具体形は [ADR 0004](docs/decisions/0004-stage3-interference-manufacturing-dxf.md)
に記録しています。DXF展開幅は曲げ代の近似式によるもので、カタログ参照仕様では
カタログのK係数、非参照仕様では従来近似K=0.5を使います。K値の
妥当性そのものは未検証です。出典なしK=0.5は既定値として自動適用せず、
カタログ参照仕様が曲げ展開にKを使う場合は `material.k_factor
{value, source}` の明示宣言がカタログ表と一致した場合にだけ使います
（ADR 0006 未決定事項4の決定、typesafe-ai判定）。明示宣言が無い場合と
表の範囲外の場合はK・DXFを未検証と表示し、DXFを書き出しません。
カタログ初期値の出典は捏造せず「出典なし」と明記しています。

段5cはアセンブリ仕様（`schema: sumitsubo-assembly-v1`、部品仕様と
別ファイル。正常例は `examples/sensor_mount_assembly.json`）で、
部品インスタンスごとに部品仕様参照（パス・名前・版・SHA-256）と配置
（平行移動と軸＋角度の回転）を宣言し、全部品対（外部STEP keepout・
keepout箱を含む）の干渉を実形状で判定します。規定は干渉なし＋最小すきま
`min_gap_mm` 以上で、対ごとの上書きと接触許可対を明示宣言でき、
許可なし接触（距離0・交差体積0）は不合格です。前段で外形箱により絞り
（`--no-prune` で全対を詳細測定でき、結果が一致します）、詳細段で
交差体積・最小距離・最近点を測り、対ごとに理由付き結果を返します。
接触許可対は距離0を許すことを基本とし、最小接触面積・期待法線を
宣言した場合は面積・向きまで検査します（ADR 0006 未決定事項5の決定、
typesafe-ai判定。未宣言の場合は理由文に明示します）。拘束（同軸・
面接触・締結隙間）は配置ソルバでなく、宣言配置が満たすべき検査として宣言します。
段6b の [fastener_gap](docs/spec-schema.md#段6b-締結部品の隙間adr-0007) は
接触許可対でも、穴半径から軸半径と偏心量を引いた最小片側隙間を検査します。
平行で軸方向に重なる円筒が対象です。未宣言時は unverified（optional）で、
はめあい等級は未検証です。
外部STEPはパスとSHA-256を書き、`effects.reads` への `external_step`
宣言が必須で、未宣言読み取り・ハッシュ不一致は生成前に弾きます。
部品仕様のハッシュ不一致も生成前に弾きます。判定は `judge.sigil`、
測定は `worker.py`（build123d別プロセス）で、結果は `stage5c`／
`overall`／`conformance` で出ます。部品単体の段2・段3適合は
アセンブリ実行では再検証せず未検証と表示します。

段6cでは [正常例](examples/assembly_ap242.json) のようにアセンブリの
トップレベルに `"ap242": {}` を置き、`effects.writes` に `step` を宣言します。
省略時はAP214のままです。OCCTで書き出して読み戻し、配置と製品名に
格納した部品仕様参照を項目ごとに照合します。判定は `checks` の
`scope=stage6c` と `overall` に出ます。詳細は [仕様](docs/spec-schema.md#段6c-アセンブリのap242往復) を参照してください。

段6d では `fasteners[].occupied.kind` に `nut` と `washer` を追加しました。
[宣言した外径・内径・厚さ](docs/spec-schema.md#段6d-ナットとワッシャー) で中空円筒を配置し、
ボルトを含む全対で干渉を検査します。接触する対は `contact_allowed` に明記してください。
出典が無い場合は `source` に「出典なし」と書きます。

段6e では `"ap242": {"fasteners": true}` と宣言すると、`fasteners[]` の
規格・呼び・出典・占有形状の種別と寸法・配置を、宣言した占有形状とともに
AP242へ書き出して読み戻し、項目ごとに宣言と照合します
（[正常例](examples/assembly_ap242_fasteners.json)、[仕様](docs/spec-schema.md#段6e-締結部品のap242往復)）。
`"ap242": {}` のままでは従来どおり締結部品は書き出さず、未検証と表示します。
規格品の生成や規格値の正しさの検証は行いません。

段6f は幾何公差に真直度・真円度・円筒度の形状公差を加えます（データム不要、付着先は円筒形状の名前つき形状要素、
AP242 PMI宣言時は書き出しと読み戻し照合。正常例は
[examples/stepped_shaft_form_tolerances.json](examples/stepped_shaft_form_tolerances.json)、
[仕様](docs/spec-schema.md#段6f-幾何公差の種類拡張)）。現物が公差内かは製造後検査の領域で未検証です。

段6g は幾何公差に傾斜度（`angularity`、理論角度 `angle_deg` が必須）・対称度（`symmetry`）・
円周振れ（`circular_runout`）・全振れ（`total_runout`）を加えます（いずれもデータムがちょうど1つ必要。
対称度・振れのデータムは軸、付着先は円筒形状）。判定は付着先とデータムの公称の関係
（傾斜度は公称の角度が `angle_deg` と一致、対称度は穴軸群がデータム軸について反対側に対をなす、
振れはデータム軸と同軸）を実形状から確かめます。AP242 PMI宣言時は4種ともOCCTでSTEPに書き出して
読み戻し、種類・値・付着面・データム参照を照合します。**傾斜度の理論角度 `angle_deg` はOCCTの
幾何公差オブジェクトに保持欄が無くSTEPに書けないため、PMI照合の対象外で未検証**です
（`pmi_theoretical_angle:<id>`、unverified/optional。角度の公称整合はモデル上検査で行います）。
正常例は
[examples/round_flange_orientation_runout.json](examples/round_flange_orientation_runout.json)、
[仕様](docs/spec-schema.md#段6g-幾何公差の種類拡張2)。

段6i では、CIのGateが段6hの試験を実行していなかった列挙漏れを直し、`test_*.py` の実ファイルと
Gate（`.github/workflows/gate.yml`）の列挙が一致することを毎回照合します（`check_gate_tests.py`。
列挙漏れ・残骸・重複があればGateが失敗します。照合自体の試験は `test_gate_enumeration.py`）。
また輪郭度の付着先が型の名前つき形状要素（平面か円筒面）に限られることを、段1と判定の両方で試験しています。
照合が見るのは「試験が実行されること」までで、試験の中身の十分さは保証しません。

段6h では[線・面の輪郭度](docs/spec-schema.md#段6h-輪郭度と理論寸法)を追加しました。
[フランジの例](examples/round_flange_profile.json)では、外周の線の輪郭度と上面の面の輪郭度に
それぞれ付着先と同じ名前を `theoretical_feature` で指定し、その公称形状を理論形状とします。
OCCT 8.0.1.1 で `LINE_PROFILE_TOLERANCE`（データムなし）と
`SURFACE_PROFILE_TOLERANCE`（データム B）を AP242 に書き出し、読み戻した種類・値・付着面・
データム参照が一致しました。理論形状の参照名は独立した PMI としては書き出さず、
`pmi_theoretical_feature:<id>` で未検証と明示します。

段6j では、アセンブリ仕様に `"ap242": {"part_pmi": true}` を明示宣言した場合（`fasteners: true` 併用可）、
`parts[]` 内の各部品の宣言寸法・板厚・穴径・段径/段長さ・データム・幾何公差・材料名と密度・検証特性（体積・重心）を
AP242 へ書き出して読み戻し、部品インスタンスごとに宣言と照合します（`scope=stage6j`、必須検査。
[正常例](examples/assembly_ap242_part_pmi.json)、[仕様](docs/spec-schema.md#段6j-アセンブリ内部品のpmi往復)）。
宣言なしの `"ap242": {}` や AP214 のままでは従来どおり内部品PMIは書き出しません。
書けない項目（注記自由文・図形PMI・密度未宣言材料・付着面未対応寸法）は未検証と明示し合格と偽りません。
他の読み手での解釈、傾斜度の理論角度・輪郭度の理論形状参照の独立出力は引き続き未検証です。

段6k では、`"ap242": {"fasteners": true, "fastener_pmi": true}` を宣言すると、
ボルトの頭部径・頭部高さ・軸径・軸長、ナットとワッシャーの外径・内径・厚さを
占有形状の面に結び付けた寸法PMIとして往復照合します（[正常例](examples/assembly_ap242_fastener_pmi.json)、
[仕様](docs/spec-schema.md#段6k-締結部品の寸法pmi往復)）。
`stage6k` は必須検査です。頭部と軸が同径で境界面が消える場合は個別寸法を未検証とします。
規格値の正しさや他の読み手での解釈は未検証です。

段5dは幾何公差の宣言（`datums`／`geometric_tolerances`、正常例は
`examples/mounting_bracket_geometric.json`、
`examples/round_flange.json`、`examples/stepped_shaft.json`）で、
付着先を面の番号ではなく
型が定める名前つき形状要素（`base.bottom`、`wall.outer`、
`hole:mount_holes`、`flange.bottom`／`flange.top`／`flange.outer`、
`shaft.face0`〜`shaft.faceN`、`shaft:<段id>` 等）で指します。
直角度のデータムは平面だけでなく軸（穴・段・外周）も許し、
シャフト端面の直角度（データムは段の軸）と段どうしの同軸度を
公称関係まで含めて検査します。種類は ISO 1101 に対応する
平面度・平行度・直角度・位置度・同軸度の5種（段6fで真直度・真円度・円筒度の形状公差3種、段6gで傾斜度・対称度・円周振れ・全振れの4種、段6hで線・面の輪郭度を追加した計14種）で、それ以外は未対応として
段1で弾きます。段1チェッカが付着先・データムの存在と種類適合、
データム定義、公差値、位置度・同軸度の直径公差域の明示、位置度と
`holes[].position_tol_mm` の等価（`value_mm = 2×position_tol_mm`、
ADR 0006 未決定事項6の決定、typesafe-ai判定）を検査し、ワーカーが
実形状から名前つき形状要素を特定して法線・穴軸を測定し、判定器が
公称幾何関係（平行・直角・位置度の中心ずれ・同軸）の矛盾を必須検査
（`scope=stage5d`）として判定します（不合格なら総合も fail）。
現物が公差内かは製造後検査の領域であり、生成モデルでは検証できない
ため、`geometric_tolerance_physical`（`scope=optional`、`unverified`）で
範囲外・未検証と毎回明示し、総合判定は落としません（未決定事項1の
決定、typesafe-ai判定）。宣言の写しと形状要素の測定は結果JSONに含め、
段5eのPMI照合へ接続します。

段5eはAP242意味的PMI（正常例は `examples/mounting_bracket_pmi.json`、
`examples/round_flange.json`、`examples/stepped_shaft.json`）で、
部品仕様に任意項目 `pmi`（`{}` でよい。許可キーは `notes`／`graphical`
のみ）を宣言した仕様だけ、STEPをAP242で書き出します（未決定事項3の
決定、typesafe-ai判定。宣言なしの部品仕様は従来どおりAP214で、
仕様に書いていない出力形式変更はしません）。`pmi` 宣言には
`effects.writes` への `step` 宣言が必須です。ワーカーがOCPを直接使い
（`write.step.schema=AP242DIS`、`SetDimTolMode`）、宣言寸法・板厚
（2面間の線形距離寸法）・穴径（穴ごとの直径寸法）・幾何公差
（平面は1件、穴グループは穴ごとに1件。位置度・同軸度は直径公差域）・
データム（平面は1件、穴グループは全穴面を持つパターンデータム）・
材料名と密度（直接宣言またはカタログ解決値。密度は単位なしの比で
書かれ、単位g/cm³は仕様の規約で補います）・検証特性（体積・重心）を
書き、`SetGDTMode` で読み戻します。判定器が項目ごとに種類・値・
許容差・公差域・データム参照の順序・付着面幾何（平面は同一平面、
円筒は中心と径）を仕様と照合し、項目数で余分なPMIも検出します
（`scope=stage5e`、必須。不合格なら総合も fail）。切削型では
フランジ外径・中央穴径の直径寸法、フランジ厚さの線形距離寸法、
シャフト全体長さ・段長さの線形距離寸法と段径の直径寸法も書きます。
段径は上限偏差が負になり得るため、偏差帯の中点を値、帯の半幅を
上下許容差として書く限界値等価形にします（許容限界は基本寸法＋
下限偏差〜＋上限偏差と同じ。負の上限許容差をOCCTへ渡すと読み戻し値が
壊れる実測に基づきます）。許容差は
`tol_minus` を非負の大きさで渡し、STEPテキストの `TOLERANCE_VALUE`
の `lower_bound` が `-tol_minus`、`upper_bound` が `tol_plus` である
ことを別経路でも照合します（OCCT読み戻しは符号を落とすため）。
書けない項目は未検証と明示し合格と偽りません: 注記自由文
（`pmi.notes`。正本は仕様JSONに置き段4マニフェストに含めます）と
図形PMI（`pmi.graphical: true`。意味的PMIのみ書き出し、人が見る
寸法線・枠は書いていません）の要求、付着面対応の無い寸法id、
密度未宣言時の材料（0で代用しません）は `scope=stage5e` の
`unverified` になり総合も未検証になります。図形PMIを書いていないことと、
他の読み手（NIST STEP File Analyzer等）での解釈が未検証であることは
`scope=optional` の未検証チェックで毎回明示します（照合はOCCTの
書き出しと読み戻しの組で行うため、同じ基盤の共通誤りが残ります）。
アセンブリ内部品へのPMIは `ap242.part_pmi: true`（段6j）を宣言した場合に往復照合します（未宣言時は未検証）。
対応範囲の実測表はADR 0006決定7にあります。

段4は出所証明 CLI（`attest.py`）が、仕様の写し・生成パラメータ・
バックエンドの版（版固定した依存一式の導入版）・検査結果・生成物
（STEP/STL/DXF）の SHA-256 をマニフェスト（正規化 JSON、時刻を含まない）に
まとめ、forge-attest（goodnasubi/sigil-forge-attest）でマニフェストを
成果物として署名・検証します。材料カタログ参照仕様ではカタログの
SHA-256 と解決結果（密度・K係数・出典）もマニフェストに入ります。
アセンブリ仕様では部品仕様と外部STEPのパス・SHA-256もマニフェストに
入り、改変で検証が落ちます。
検証は署名の検証に加えて、手元の仕様・
検査結果・生成物・材料カタログを再計算してマニフェストと照合し、`pass`／`fail`／
`unverified`（署名を検証できなかった。合格と偽らない）の3値で出します。
生成物を1バイト変えても、仕様や検査結果や材料カタログを変えても検証は落ちます。
**ハッシュはマニフェスト作成時点の成果物の同定であり、再生成したときの
バイト列の完全一致（再現性）は主張しません**（STEP には生成時刻等が入り
得るため）。再現性は仕様と版固定で再生成し、測定値が一致することで示します。
具体形は [ADR 0005](docs/decisions/0005-stage4-provenance-manifest.md) に
記録しています。秘密鍵はリポジトリに置かず、試験用の鍵は試験の中で作ります。

### まだできないこと

- ISO 286はめあいの対応範囲外（`H7`／`f7`／`g6`／`h6`／`h7`／
  `k6`／`m6`／`n6`／`p6` 以外のクラス、基本寸法120mm超）。範囲外は
  未検証として受け付けず、理由付きで弾きます。規格原文そのものは
  未確認で、表は公知の表の出典を明記して使っています
  （[docs/spec-schema.md](docs/spec-schema.md) §4）。
- 標準締結部品の生成、ねじ山・座面の詳細やナットの六角面の検査。規格値の正しさも未検証です。
- AP242 PMIのうち注記自由文と図形PMI（人が見る寸法線・枠）は
  書き出せません。要求した場合は未検証と表示します。他の読み手での
  AP242 の解釈も未検証です（アセンブリ内部品のPMIは
  `ap242.part_pmi: true` を宣言した場合に往復照合し、未宣言時は未検証です）。
  締結部品参照・配置の往復は `ap242.fasteners:true` を宣言した場合だけ検査し、
  ねじ山・座面・六角面は書き出さず未検証と表示します。
- `l_bracket`／`flat_panel`／`round_flange`／`stepped_shaft`／`spacer`／`u_channel` 以外の形状。
  型と工法が合わない仕様（板金型は `sheet_metal`、切削型は `machining`）、
  原点が角でない仕様（例: `examples/center_origin_bracket.json`）、
  座標軸の対応が x=length／y=width／z=height でない仕様は、段2で対応外として
  弾きます。
- 曲面どうしの接触面積の測定。接触面積は平面どうしの接触で測ります
  （自由形状の外部STEP keepout 自体は段5cで使えます）。
- 輪郭度の独立した理論寸法のSTEP出力、断面の指定、公差域の評価。傾斜度の理論角度のSTEP書き出し（OCCTに保持欄が無い）、対称度の中心面データム、中心軸が z 軸に平行でない円筒の対称度。現物が幾何公差内かどうかの検査（製造後検査の領域で、未検証と明示します）。
- 通信や製造機への直接送信を宣言した設計の実行。人間の承認境界はまだ無く、
  `effects.network` が `none` でない、または `effects.machine_send` が
  `false` でない仕様は生成へ進みません。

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

## Sigil 一族での位置づけ

- **forge-attest（出所証明）**: 設計仕様、パラメータ、バックエンドとその版、
  検査結果、生成物のハッシュをマニフェストにまとめ、forge-attest で
  署名・検証します（段4、`attest.py`）。「どの仕様から、どの道具の版で、
  検査を通って生まれた部品か」を後から確かめられるようにするためです。
- **Atelier（IDE／工房）**: 検品室の「部品検査（墨壺）」で、検査結果・
  マニフェスト・検証結果の JSON を読み込み、仕様一覧と検査結果
  （合格／不合格／未検証、overall／conformance、署名検証結果）を表示します
  （段4、goodnasubi/sigil-atelier-desk）。Atelier は署名を再検証せず、
  `attest.py verify` の結果を表示します。人間の承認境界の置き場としての
  接続は今後です。
- **Blender 資産**: 可視化・説明・動画素材には使えますが、製造部品の
  寸法正本にはしません（メッシュ中心で公差を持たないため）。
  生成物を Blender へ渡して見せる一方向連携は将来像です。

## 対象範囲

対象は汎用製造、保守部品、防災・インフラ維持などの一般用途です。
特定兵器の設計は扱いません。

設計プログラムの効果は構造化して宣言し（読み取り対象、書き出し先と形式、
通信の有無、製造機への直接送信の有無）、既定では通信なし、書き出し先は
指定フォルダのみとします。製造機への直接送信は効果として宣言し、
人間の承認境界を必須にします（ADR 0001 決定 7）。
