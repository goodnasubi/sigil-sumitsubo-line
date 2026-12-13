# 段2 幾何バックエンド実測（2026-12-13）

ADR 0001 の決定4・6で未決定だった「バックエンドの具体選定と、
配布形態ごとのライセンス確認」への回答として、候補を実測・評価した記録です。
選定結果は [ADR 0002](decisions/0002-backend-selection.md) にあります。
実測コードは [experiments/backend-20261213/](../experiments/backend-20261213/)
にあります（生成物 STEP／STL と venv はコミットしていません）。

## 実測の形

- 環境: Ubuntu 24.04.5 LTS（x86_64）、Python 3.12.3、pip 24.0、4コア、
  メモリ7.8GiB、ディスク空き約66GB。
- 題材: L字ブラケット。底板80(x)×40(y)×3(z)mm、立壁80×3×27mm
  （外形80×40×30mm）、底板に穴4個 φ4.5mm、中心
  (10,10)／(70,10)／(10,30)／(70,30)mm、貫通。
- 測ること: 導入手順・所要・容量・版、パラメトリック生成、STEP書き出し、
  STEP読み戻しで外形寸法・体積・円筒面（半径・軸・中心）取得、STL書き出し、
  パラメータ変更での再生成追随、宣言とずらした場合の検出、実行時間、
  別プロセス＋JSON入出力の境界。
- FreeCAD／OpenSCAD は導入コストとSTEP対応を机上評価とし、理由を §4 に書きます。

## 1. build123d（実測）

- 版: build123d 0.14.0、OCP（cadquery-ocp-novtk）8.0.1.1.0、numpy 2.5.5、
  scipy 1.18.1。Requires-Python >=3.11,<3.15。
- 導入: `pip install build123d==0.14.0` で316秒（ダウンロード約241MB、
  この環境の回線約1.3〜2.6MB/sが支配的）。全51パッケージがwheelで
  ソースビルド0件。版固定は `build123d==0.14.0`＋freeze一式で可能。
- 容量: venv 818MiB。最大wheelは threejs_materials 89.8MB、
  OCP 66.8MB、scipy 35.3MB。本体は0.554MBで、依存が重い。
  venvを512MiBのtmpfs上に置くと容量不足で失敗するため、置き場所に注意。
- 生成・往復: 生成約0.05秒、STEP書き出し0.01〜0.08秒、STL約0.03秒、
  STEP読み戻し約0.02〜0.03秒、測定約0.014秒。
  読み戻し後の外形80×40×30mm・体積15,889.148246mm³は宣言・解析値と差0。
  面12（平面8＋円筒4）、妥当性検査は正常。円筒面4面とも半径2.25mm、
  軸方向(0,0,1)、軸のxyが穴中心と一致。
  STEP（AP214）36,531バイト、STL 102,684バイト。
  新規プロセス＋timestamp固定でSTEPはバイト一致した。
- パラメータ変更: 板厚3→4mm（全高30mm固定）で体積18,785.530995mm³、
  長さ80→90mmで外形90×40×30mm・体積17,899.148246mm³と追随。
  宣言80mmに対して実物90mmは、読み戻し外形の差+10.0mmで検出できる。
- 境界: 別プロセス＋JSON入出力は綺麗に包める。標準出力はJSONのみ、
  成功時は標準エラー空・終了コード0、不正入力は終了コード2・標準出力空・
  エラーは標準エラー。ただし単発実行4.1〜4.5秒のうちimportが
  約3.5〜5.1秒を占めるため、部品ごとの単発起動ではなく
  常駐ワーカーかバッチ化が前提になる。
- 癖: `is_valid`／`geom_type` は0.14.0ではプロパティ。
  円筒面の `face.center()` は面上の点であり軸中心ではないため、
  穴中心はOCPの `BRepAdaptor_Surface(...).Cylinder().Axis()` から取る。
  軸位置のzはカッター原点の名残（-1.0）が往復でも保存されるため、
  検査側で軸上の点として正規化が要る。

## 2. CadQuery（実測）

- 版: cadquery 2.8.0、cadquery-ocp 7.9.3.1.1（OCCT 7.9系）、vtk 9.6.2、
  全44パッケージ。wheelあり（本体201.9kB、OCP 67.8MB）で
  `cadquery==2.8.0`＋freezeによる版固定が可能。
- 導入: pip導入321秒（再実行分。回線約1.1〜1.4MB/s）。
  venv 1.71GiB、pipキャッシュ約453MiB。vtk／casadi／scipy／numba等の
  依存が大きく、build123dの約2倍の容量。
- 生成・往復: 生成0.20〜0.31秒、STEP書き出し0.008〜0.034秒、
  STL書き出し0.038〜0.108秒、STEP読み戻し＋測定0.027〜0.079秒。
  読み戻し外形80.0×40.0×30.0mm（誤差0.0）、
  体積15,889.148246mm³（解析値との差約1e-11mm³）、面12（円筒4）。
  円筒面は半径2.25mm×4、軸xyが穴中心と一致、軸方向(0,0,-1)。
  STEP 41,129バイト、STL 102,684バイト。
- パラメータ変更: 板厚3→4mmで体積20,865.530995mm³（立壁の高さ定義が
  build123d側の実測と異なるため、体積の絶対値は候補間で直接比べない）、
  長さ80→90mmで外形dx=90.0mm・体積17,899.148246mm³と追随。
  宣言80mmとの差+10.0mmで不一致を検出できる。
- 境界: 別プロセス＋標準入力JSON→標準出力JSONのみ（診断は標準エラー、
  成功0／異常1、標準出力の汚染なし）を実証。ただしimportが
  初回11.5秒／暖機5.8秒と支配的で、常駐ワーカー／バッチ向き。

## 3. 実測の比較表

| 項目 | build123d 0.14.0 | CadQuery 2.8.0 |
|---|---|---|
| 幾何基盤 | OCP 8.0.1.1.0（OCCT系） | OCP 7.9.3.1.1（OCCT 7.9系） |
| pip導入 | 316秒、約241MB | 321秒（再実行分） |
| venv容量 | 818MiB、51パッケージ | 1.71GiB、44パッケージ |
| 生成 | 約0.05秒 | 0.20〜0.31秒 |
| STEP書き出し | 0.01〜0.08秒、36,531B（AP214） | 0.008〜0.034秒、41,129B |
| STEP読み戻し＋測定 | 約0.03〜0.04秒 | 0.027〜0.079秒 |
| 読み戻し外形・体積 | 誤差0 | 外形誤差0、体積誤差約1e-11mm³ |
| 円筒面（穴） | 半径・軸xy一致 | 半径・軸xy一致 |
| STL書き出し | 約0.03秒、102,684B | 0.038〜0.108秒、102,684B |
| 単発実行の支配項 | import約3.5〜5.1秒 | import初回11.5秒／暖機5.8秒 |
| JSON境界 | 標準出力JSONのみ、異常時2 | 標準出力JSONのみ、異常時1 |
| 版固定 | `==`＋freeze、全wheel | `==`＋freeze、wheelあり |

導入時間はこの環境の回線速度に支配されるため、CIでは変わります。
両者ともSTEP往復検査（外形・体積・穴径・穴位置）に必要な測定が取れ、
宣言ずれの検出もできました。差は主に容量（818MiB対1.71GiB）、
import時間、生成時間、APIの形に出ます。

## 4. FreeCAD／OpenSCAD（机上評価、実測せず）

- **OpenSCAD**: 導入は軽い（Ubuntu noble universeに2021.01-6build4、
  deb約3.4MiB。公式AppImage安定版約39MB）。ヘッドレスCLIは可能。
  ただし公式マニュアルのImport／Export一覧にSTEPが無く、メッシュ中心のため、
  STEP読み戻し往復検査を担う主バックエンドにはならない。
  STEP非対応が公式文書で確定しているため、実測は不要と判断しました。
- **FreeCAD**: STEP入出力とヘッドレス実行（FreeCADCmd）は可能で、
  往復検査自体は担える見込み。ただしUbuntu 24.04標準リポジトリに候補が無く、
  公式AppImageは約730〜780MB、conda-forgeは数GB級、pip経路なし。
  CIではキャッシュなしだと毎回約0.75GB取得になり、版固定も
  AppImageのファイル名＋ハッシュ管理が要ります。
  build123d／CadQueryでSTEP往復が足りる実測結果が出たため、
  今回は実測せず机上評価としました。別実装による相互検証が
  必要になった時点で、AppImageのヘッドレス起動可否から実測します。
- **pythonocc-core**: LGPL-3.0、conda前提。OCPが同じOCCTを
  Apache-2.0ラッパー＋pip wheelで提供するため、候補から外しました。

## 5. ライセンス一次確認と配布形態

**本節は法的助言ではありません。** 一般論の整理であり、配布形態を決める際は
原文確認と、必要なら専門家確認が要ります。

| 対象 | ライセンス（一次資料） |
|---|---|
| build123d | Apache-2.0（公式リポジトリのLICENSE／NOTICE、README明記） |
| CadQuery | Apache-2.0（README・setup.py明記。GitHub自動判定のNOASSERTIONは形式による判定漏れとみられる） |
| OCP（cadquery-ocp） | 本体（設定・生成ソース）はApache-2.0。ただし同梱OCCTヘッダ／wheel内OCCTライブラリはLGPL-2.1＋例外。「全部Apache-2.0」ではない二層構造 |
| OCCT | LGPL-2.1＋Open CASCADE Exception 1.0（商用ライセンスとの選択制）。公式ドキュメントがリンク側アプリへ表示・ソース・改変版実行可能性への注意を明記 |
| FreeCAD | LGPL系。LICENSE本文はLGPL-2.1全文だが公式ドキュメントは「version 2 or superior」と表記が食い違うため、版範囲は未確定として残す |
| OpenSCAD | GPL-2.0-or-later＋CGALリンク例外 |
| pythonocc-core | LGPL-3.0 |

配布形態ごとの含意（一般論）:

- **(a) 別プロセス実行・バックエンド非同梱**: 利用者がpip等で導入した
  バックエンドを子プロセスとして呼び、ファイルで受け渡す形。
  バックエンドを配布していないため、LGPL／GPLのソース提供義務は
  原則生じず、最も軽い。段2の既定形とします。
- **(b) 同梱配布**: Apache-2.0部分は表示中心。LGPL部分（OCCT等）は
  ライセンス同梱・対応ソース提供・改変表示が求められる。
  GPL部分（OpenSCAD）は全体のGPL条件とソース提供が論点になる。
- **(c) 動的リンク**: LGPLは表示＋ソース入手可能性＋
  再リンク／差し替え可能性。GPLは動的リンクでも全体対象というのが
  一般的立場。Apache-2.0とGPL-2.0の非互換にも注意が要る。

未確認として残すもの: FreeCADのLGPL版範囲、OCP wheel内OCCT以外の
同梱ライブラリ棚卸し、OpenSCAD配布バイナリ全体の条件。
いずれも同梱・リンクを検討する段で棚卸しします。

## 6. CI再現性

- build123d／CadQuery: GitHub Actions ubuntu-latestで
  setup-pythonによるPython版固定＋pip `==`版固定が可能。
  OCP wheel約67MBの取得が支配項で、キャッシュが効きます。
- FreeCAD／OpenSCAD: pip経路なし。厳密な版固定はAppImageの
  ファイル名＋SHA-256。FreeCADはキャッシュなしで毎回約0.75GB取得、
  apt版OpenSCADはランナー依存で版が揺れます。

## 7. 選定（typesafe-ai正式判定）

評価軸は実測結果を見る前に固定しました:
(1) Sigil理念適合（仕様が正本、境界分離、別プロセス＋JSON）＞
(2) STEP往復測定能力 ＞ (3) 導入とCI再現性 ＞
(4) APIの扱いやすさと保守性 ＞ (5) ライセンスと配布含意 ＞
(6) 将来拡張（DXF、PMI、アセンブリ、干渉）。

判定結果（jev-1.13.0）: **build123d 0.93／CadQuery 0.07／
FreeCAD 0.0／OpenSCAD 0.0、confidence 0.91**。接戦ではありません。
入出力JSONは作業記録として保存しています。

## 8. 出典（2026-12-13確認）

- build123d公式リポジトリ: https://github.com/build123d/build123d
- CadQuery公式リポジトリ: https://github.com/CadQuery/cadquery
- CadQuery setup.py: https://github.com/CadQuery/cadquery/blob/master/setup.py
- OCP公式リポジトリ: https://github.com/CadQuery/OCP
- OCCT公式リポジトリ: https://github.com/Open-Cascade-SAS/OCCT
- OCCT公式ドキュメント License: https://occt3d.com/dev/doc/overview/html/occt_public_license.html
- OCCT公式ドキュメント Introduction: https://occt3d.com/dev/doc/overview/html/index.html
- FreeCAD LICENSE: https://github.com/FreeCAD/FreeCAD/blob/main/LICENSE
- FreeCAD公式リポジトリ: https://github.com/FreeCAD/FreeCAD
- FreeCAD公式ドキュメント licence.md: https://github.com/freecad/freecad-documentation-docusaurus/blob/HEAD/docs/development/licence.md
- OpenSCAD公式 About: https://openscad.org/about.html
- OpenSCAD公式旧Licenseページ: https://app.openscad.org/www2/www2.openscad.org-20211230/license/index.html
- OpenSCAD公式マニュアル（Import／Export一覧）: https://app.openscad.org/documentation/manual/OpenSCAD_User_Manual.html
- pythonocc-core公式リポジトリ: https://github.com/tpaviot/pythonocc-core
- cadquery-ocp PyPI: https://pypi.org/project/cadquery-ocp/
- Ubuntu noble openscad: https://launchpad.net/ubuntu/noble/+source/openscad
- FreeCAD stable PPA: https://launchpad.net/~freecad-maintainers/+archive/ubuntu/freecad-stable/+packages

サイズ等の二次情報（FreeCAD AppImage約730〜780MB等）は、
公式リリースで確定するまでの概算として扱います。
