# 段5 調査の実測コード（2026-12-13）

段5「部品ライブラリ・アセンブリ・PMI」の設計調査で使った実測スクリプトです。
結果のまとめは [docs/stage5-research.md](../../docs/stage5-research.md)、
決定の草案は [ADR 0006](../../docs/decisions/0006-stage5-parts-library-assembly-pmi.md)
にあります。段5の実装ではありません（`sumitsubo.py`／`worker.py`／
`judge.sigil` には手を入れていません）。

生成物（STEP）と venv はコミットしません。`results/` には実測時の標準出力
（JSON）をそのまま置いています。

## 環境

- Ubuntu 24.04.5 LTS（x86_64、Linux 6.18）、4コア、メモリ15GiB
- Python 3.13（CI の gate は Python 3.12。3.12 での再実行は未検証）
- `requirements-backend.txt` の版固定一式（build123d 0.14.0、
  cadquery-ocp-novtk 8.0.1.1.0 = OCCT 8.0.1）

## 再現

```sh
python3 -m venv /path/to/venv
/path/to/venv/bin/pip install -r requirements-backend.txt

cd experiments/stage5-20261213
# AP242 の寸法公差1件・幾何公差1件・データム1件の往復（引数: 出力 上の許容差 下の許容差）
/path/to/venv/bin/python pmi_roundtrip.py /tmp/s5/a.step 0.1 0.1
/path/to/venv/bin/python pmi_roundtrip.py /tmp/s5/b.step 0.0 0.5
/path/to/venv/bin/python pmi_roundtrip.py /tmp/s5/c.step 0.1 -0.1
# 寸法3種・幾何公差4種・データム3つ・材料・検証特性・注記の対応表
/path/to/venv/bin/python pmi_matrix.py /tmp/s5/m.step
# 配置・部品間干渉・自由形状の隣接部品・アセンブリ往復・計算量
/path/to/venv/bin/python assembly_interference.py /tmp/s5/asm.step
```

| スクリプト | 結果 | 所要（この環境） |
|---|---|---|
| `pmi_roundtrip.py` | `results/pmi_roundtrip_{magnitude,asymmetric,signed_lower}.json` | 各約1.8秒 |
| `pmi_matrix.py` | `results/pmi_matrix.json` | 約1.8秒 |
| `assembly_interference.py` | `results/assembly_interference.json` | 約23秒（大半は125部品の全対検査） |

所要の大半は build123d の import です。時間の値は環境で変わります。

## 注意（OCP の扱い）

- OCP 8.0.1 では `TDF_Label.FindAttribute` の出力引数が Python 側の
  オブジェクトへ戻らない型がある（`XCAFDoc_Dimension` 等、子ラベルに中身を
  持つ属性）。既存属性を返す `XCAFDoc_Dimension.Set_s(label)` 等で取り出している。
  `XCAFDoc_Material`／`XCAFDoc_Volume`／`XCAFDoc_Centroid` は
  `FindAttribute` で値が取れた。
- 型の合わない属性クラスを `FindAttribute` に渡すとプロセスが落ちることがあった
  （segmentation fault）。`IsAttribute` で確かめてから取り出すこと。
- ラベル列は `OCP.OCP.collections.Sequence_TDF_Label`、
  `TopoDS.Face`（`_s` なし）を使う（OCP 8 系の名前）。
