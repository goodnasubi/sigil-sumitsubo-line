# バックエンド実測コード（2026-12-13）

段2の幾何バックエンド選定に使った実測スクリプトです。結果と選定は
[docs/backend-measurement.md](../../docs/backend-measurement.md) と
[ADR 0002](../../docs/decisions/0002-backend-selection.md) に記録しています。

生成物（STEP／STL）と venv はコミットしません。再現は次の手順です
（venv は 0.8〜1.7GiB になるため、容量の小さい tmpfs 上には置かないこと）。

```sh
# build123d
python3 -m venv /path/to/venv-b123d
/path/to/venv-b123d/bin/pip install build123d==0.14.0
/path/to/venv-b123d/bin/python build123d/measure_bracket.py --suite

# CadQuery
python3 -m venv /path/to/venv-cq
/path/to/venv-cq/bin/pip install cadquery==2.8.0
/path/to/venv-cq/bin/python cadquery/measure_cadquery.py < /dev/null
```

版の完全な固定は各フォルダの `requirements-freeze.txt` を参照してください。
どちらのスクリプトも、L字ブラケット（外形80×40×30mm、板厚3mm、
穴φ4.5mm×4個）の生成、STEP／STL書き出し、STEP読み戻し測定、
パラメータ変更ケースを含み、結果をJSONで標準出力へ出します。
