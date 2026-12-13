#!/usr/bin/env python3
"""Sumitsubo 段2・段3・段5b 駆動 CLI（薄い駆動部）。

仕様 JSON（part_type: l_bracket / flat_panel）から板金部品を生成し、STEP/STL/DXF を宣言フォルダへ
書き出し、書き出した STEP を読み戻して測定し、宣言公差・干渉・製造条件と
照合した最終 JSON を標準出力へ出す。終了コードは不合格時1、それ以外0
（stage2/stage3 pass かつ overall/conformance が unverified の場合は0）。

流れ:
  1. 段1チェッカ（checker.sigil）を実行する。fail なら生成へ進まない。
     材料カタログ参照（material.catalog）がある仕様では、effects.reads に
     "materials" が宣言されている場合にだけカタログ（--materials、既定は
     materials/catalog.json）をチェッカへ渡して解決させる（段5b）。
     解決した密度・K係数とカタログの SHA-256 は測定JSONへ載せて判定器へ渡す。
     K が解決できていない（表の範囲外・明示宣言なし）場合は DXF を
     書き出さず、判定で未検証になる（既定値で代用しない）。
  2. 効果境界検査: 書き出しは仕様 effects.writes で宣言された形式・
     フォルダのみ。network が none でない、machine_send が true の場合は
     進まない。宣言外形式・宣言フォルダ外への書き出し要求は弾き、
     ファイルを作らない。
  3. worker.py（build123d、別プロセス）を単発起動し、生成〜書き出し〜
     読み戻し測定を1起動に束ねる（ADR 0003）。
  4. judge.sigil で測定値と宣言を照合し、最終 JSON を出す。

宣言フォルダ（effects.writes[].dir）は現在の作業ディレクトリからの
相対パスとして解釈する。生成ファイル名は <部品名>.<形式>。

使い方:
  sumitsubo.py <仕様JSON> [--format step] [--format stl] [--out-dir out/]
               [--judge-spec <判定用仕様JSON>] [--measure-step <STEP>]
               [--sigil <sigilバイナリ>] [--python <build123d入りPython>]
               [--checker <事前build済みチェッカ>] [--judge <事前build済み判定器>]
               [--materials <材料カタログJSON>]

  --format     書き出す形式（繰り返し可）。既定は宣言された全形式。
  --out-dir    書き出しフォルダの要求。宣言フォルダと一致しなければ弾く。
  --judge-spec 生成仕様と判定仕様をずらす場合の判定用仕様（検査の検証用）。
  --measure-step 生成せず、既存 STEP の読み戻し測定と照合だけを行う。
  --sigil      Sigil 処理系の指定。既定は環境変数 SIGIL、なければ PATH の sigil。
  --python     build123d 入り Python の指定。既定は環境変数
               SUMITSUBO_PYTHON、なければ現在の Python。
  --checker / --judge 事前 build 済みバイナリ。指定が無ければ sigil で
               その場で build する（checker.sigil / judge.sigil は
               このファイルと同じフォルダにある前提）。
  --materials  材料カタログ JSON。既定はこのファイルと同じフォルダの
               materials/catalog.json。仕様が参照し読み取りを宣言した場合
               にだけ読む。
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent


def emit(obj, code):
    json.dump(obj, sys.stdout, ensure_ascii=False)
    sys.stdout.write("\n")
    return code


def rejection(check_id, reason):
    """生成へ進まない場合の最終 JSON（stage2/stage3 fail）。"""
    return emit({
        "checks": [{
            "id": check_id, "status": "fail", "scope": "stage2",
            "measured": None, "declared": None, "reason": reason,
        }],
        "stage2": "fail", "stage3": "fail",
        "overall": "fail", "conformance": "fail",
        "conformance_reason": reason,
    }, 1)


def build_sigil_program(sigil, source, workdir):
    out = Path(workdir) / source.stem
    proc = subprocess.run(
        [sigil, "build", "--raw-argv", str(source), "main", "-o", str(out)],
        capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"sigil build 失敗 ({source.name}): {proc.stderr.strip()}")
    return str(out)


def run_json(argv):
    proc = subprocess.run(argv, capture_output=True, text=True)
    if proc.stderr:
        print(proc.stderr, file=sys.stderr, end="")
    try:
        return proc.returncode, json.loads(proc.stdout)
    except (ValueError, TypeError):
        # 診断が標準出力に混ざった場合の最後の砦として、JSONらしい最終行を読む。
        for line in reversed(proc.stdout.splitlines()):
            line = line.strip()
            if line.startswith("{"):
                try:
                    return proc.returncode, json.loads(line)
                except ValueError:
                    break
        raise RuntimeError(f"JSON出力が得られなかった: {argv[0]} (exit {proc.returncode})")


def dim_nominal(spec, dim_id):
    for d in spec.get("dimensions", []):
        if d.get("id") == dim_id:
            return d.get("nominal_mm")
    return None


PART_TYPES = {
    "l_bracket": ("flange_length", "flange_width", "height"),
    "flat_panel": ("length", "width"),
}


def supported_shape_problems(spec):
    """対応形状（板金 l_bracket / flat_panel、角原点）かどうかを確かめる。"""
    problems = []
    part_type = spec.get("part_type")
    if part_type not in PART_TYPES:
        problems.append(f"part_type が未指定か未知の部品型: {part_type!r}"
                        "（明示必須。l_bracket / flat_panel）")
    if spec.get("manufacturing", {}).get("process") != "sheet_metal":
        problems.append("manufacturing.process が sheet_metal でない（対応外）")
    coord = spec.get("coordinate_system", {})
    convention = coord.get("origin_convention")
    origin = coord.get("origin", "")
    corner = convention == "corner" or (
        convention is None and (origin == "corner" or origin.endswith("_corner")))
    if not corner:
        problems.append("原点が角である規約（origin_convention: corner）が確認できない（対応外）")
    axes = coord.get("axes", {})
    if axes != {"x": "length", "y": "width", "z": "height"}:
        problems.append("座標軸の対応が x=length/y=width/z=height でない（対応外）")
    for dim_id in PART_TYPES.get(part_type, ()):
        if dim_nominal(spec, dim_id) is None:
            problems.append(f"part_type {part_type} の必須寸法id {dim_id} が宣言に無い（対応外）")
    thickness = spec.get("material", {}).get("thickness_mm", {}).get("nominal")
    if thickness is None:
        problems.append("material.thickness_mm.nominal が宣言に無い（対応外）")
    return problems


def catalog_ref(spec):
    ref = spec.get("material", {}).get("catalog")
    return ref if isinstance(ref, dict) else None


def generation_params(spec, resolved_catalog=None):
    holes = []
    for h in spec.get("holes", []) or []:
        holes.append({
            "centers_mm": h.get("centers_mm", []),
            "diameter_mm": h.get("diameter_mm", {}).get("nominal"),
        })
    rules = spec.get("manufacturing", {}).get("rules", {}) or {}
    part_type = spec.get("part_type")
    # 生成半径は宣言下限の最大値。関係制約だけの宣言でも板厚分を付ける。
    # flat_panel は曲げなしのため常に0。
    bend_radius = 0
    if part_type == "l_bracket":
        bend_radius = rules.get("bend_radius_min_mm") or 0
        if rules.get("bend_radius_min_vs_thickness"):
            bend_radius = max(bend_radius,
                              spec["material"]["thickness_mm"]["nominal"])
    if part_type == "flat_panel":
        length_mm = dim_nominal(spec, "length")
        width_mm = dim_nominal(spec, "width")
        height_mm = None
    else:
        length_mm = dim_nominal(spec, "flange_length")
        width_mm = dim_nominal(spec, "flange_width")
        height_mm = dim_nominal(spec, "height")
    # K係数: カタログ参照仕様は解決済みの場合にだけカタログ値を使い、
    # 解決できていなければ null（DXFを書かない）。非参照仕様は従来近似0.5。
    # flat_panel は曲げなしのため null。
    if part_type == "flat_panel":
        k_factor = None
    elif catalog_ref(spec) is not None:
        if resolved_catalog and resolved_catalog.get("k_status") == "resolved":
            k_factor = resolved_catalog.get("k_factor")
        else:
            k_factor = None
    else:
        k_factor = 0.5
    if resolved_catalog and resolved_catalog.get("density_g_cm3") is not None:
        density = resolved_catalog.get("density_g_cm3")
    else:
        density = spec.get("material", {}).get("density_g_cm3")
    ref = catalog_ref(spec)
    return {
        "part_type": part_type,
        "length_mm": length_mm,
        "width_mm": width_mm,
        "height_mm": height_mm,
        "thickness_mm": spec["material"]["thickness_mm"]["nominal"],
        "bend_radius_mm": bend_radius,
        "k_factor": k_factor,
        "density_g_cm3": density,
        "material_catalog": ({"id": ref.get("id"), "version": ref.get("version")}
                             if ref else None),
        "holes": holes,
        "keepout_box_mm": spec.get("clearance", {}).get("keepout_box_mm"),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="Sumitsubo 段2: 生成と読み戻し照合")
    ap.add_argument("spec", help="仕様JSON")
    ap.add_argument("--format", action="append", dest="formats",
                    help="書き出す形式（繰り返し可）。既定は宣言された全形式")
    ap.add_argument("--out-dir", help="書き出しフォルダの要求（宣言と一致が必要）")
    ap.add_argument("--judge-spec", help="判定用仕様JSON（既定は生成仕様と同じ）")
    ap.add_argument("--measure-step", help="生成せず既存STEPを測定して照合する")
    ap.add_argument("--sigil", default=os.environ.get("SIGIL") or shutil.which("sigil"),
                    help="sigilバイナリ（既定: 環境変数SIGIL、PATHのsigil）")
    ap.add_argument("--python", default=os.environ.get("SUMITSUBO_PYTHON") or sys.executable,
                    help="build123d入りPython（既定: 環境変数SUMITSUBO_PYTHON、現在のPython）")
    ap.add_argument("--checker", help="事前build済み段1チェッカ")
    ap.add_argument("--judge", help="事前build済み判定器")
    ap.add_argument("--materials", default=str(HERE / "materials" / "catalog.json"),
                    help="材料カタログJSON（既定: materials/catalog.json）")
    args = ap.parse_args(argv)

    spec_path = Path(args.spec)
    try:
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
    except Exception as e:
        return rejection("input", f"仕様JSONを読めない: {e}")
    judge_spec_path = Path(args.judge_spec) if args.judge_spec else spec_path

    with tempfile.TemporaryDirectory(prefix="sumitsubo-") as workdir:
        # --- 段1チェッカ ---
        checker = args.checker
        if checker is None:
            if not args.sigil:
                return rejection("input", "sigilバイナリが見つからない（--sigil か環境変数SIGILで指定する）")
            checker = build_sigil_program(args.sigil, HERE / "checker.sigil", workdir)
        checker_argv = [checker, str(spec_path), "--require-read", "spec"]
        ref = catalog_ref(spec)
        reads_declared = spec.get("effects", {}).get("reads", []) or []
        if ref is not None and "materials" in reads_declared:
            checker_argv += ["--materials", args.materials]
        declared_writes = spec.get("effects", {}).get("writes", []) or []
        requested = args.formats or [w.get("format") for w in declared_writes]
        for fmt in requested:
            checker_argv += ["--require-write", fmt]
        code, checker_out = run_json(checker_argv)
        if code != 0 or checker_out.get("stage1") == "fail":
            return emit({
                "stage1": checker_out.get("stage1"),
                "checks": checker_out.get("checks", []),
                "stage2": "fail", "stage3": "fail",
                "overall": "fail", "conformance": "fail",
                "conformance_reason": "段1チェッカが不合格のため生成へ進まない",
            }, 1)

        # --- 材料カタログの解決結果（段5b） ---
        # 解決そのものは段1チェッカが行う。ここでは宣言された読み取りの
        # 範囲でカタログのハッシュを取り、判定器とマニフェストへ渡す。
        resolved_catalog = None
        if ref is not None:
            resolved_catalog = checker_out.get("material_catalog")
            if not isinstance(resolved_catalog, dict) or not resolved_catalog.get("resolved"):
                return rejection("material_catalog",
                                 "材料カタログを解決できていないため生成へ進まない")
            try:
                catalog_bytes = Path(args.materials).read_bytes()
            except OSError as e:
                return rejection("material_catalog",
                                 f"材料カタログが無いか読めない: {args.materials}: {e}")
            resolved_catalog = dict(resolved_catalog)
            resolved_catalog["sha256"] = hashlib.sha256(catalog_bytes).hexdigest()
            resolved_catalog["catalog_file"] = Path(args.materials).name

        # --- 効果境界検査 ---
        effects = spec.get("effects", {})
        if effects.get("network") != "none":
            return rejection("effects_boundary",
                             "effects.network が none でないため生成へ進まない（承認境界）")
        if effects.get("machine_send") is not False:
            return rejection("effects_boundary",
                             "effects.machine_send が false でないため生成へ進まない（承認境界）")
        declared = {}
        for w in declared_writes:
            declared.setdefault(w.get("format"), w.get("dir"))
        outputs = []
        if not args.measure_step:
            name = spec.get("name", "part")
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", name or ""):
                return rejection("input", f"部品名がファイル名に使えない: {name!r}")
            params_preview = generation_params(spec, resolved_catalog)
            for fmt in requested:
                if fmt not in declared:
                    return rejection("effects_boundary",
                                     f"宣言されていない書き出し形式: {fmt}")
                if (fmt == "dxf" and params_preview["k_factor"] is None
                        and params_preview["bend_radius_mm"]):
                    # Kが解決できていない場合はDXFを書き出さない
                    # （判定で dxf_flat_pattern / k_factor が未検証になる）。
                    continue
                declared_dir = declared[fmt]
                if args.out_dir is not None:
                    want = Path(args.out_dir)
                    have = Path(declared_dir)
                    if want.is_absolute() or want.resolve() != (Path.cwd() / have).resolve():
                        return rejection(
                            "effects_boundary",
                            f"宣言フォルダ外への書き出し要求: {args.out_dir}（宣言は {declared_dir}）")
                out_path = Path.cwd() / declared_dir / f"{name}.{fmt}"
                # 宣言フォルダの外へ出ていないことを最終確認する。
                if (Path.cwd() / declared_dir).resolve() not in out_path.resolve().parents:
                    return rejection("effects_boundary",
                                     f"書き出し先が宣言フォルダの外である: {out_path}")
                outputs.append({"format": fmt, "path": str(out_path)})

            problems = supported_shape_problems(spec)
            if problems:
                return rejection("supported_shape", "；".join(problems))

        # --- worker 起動（生成〜読み戻し測定を1起動に束ねる） ---
        worker = HERE / "worker.py"
        if args.measure_step:
            worker_argv = [args.python, str(worker), "measure", "--step", args.measure_step]
            keepout_box = spec.get("clearance", {}).get("keepout_box_mm")
            if keepout_box is not None:
                worker_argv += ["--keepout-box", json.dumps(keepout_box)]
        else:
            request = {"params": generation_params(spec, resolved_catalog), "outputs": outputs}
            request_path = Path(workdir) / "request.json"
            request_path.write_text(json.dumps(request), encoding="utf-8")
            worker_argv = [args.python, str(worker), "generate",
                           "--request", str(request_path)]
        _, measurement = run_json(worker_argv)
        if isinstance(measurement, dict):
            measurement["material_catalog"] = resolved_catalog
        measurement_path = Path(workdir) / "measurement.json"
        measurement_path.write_text(json.dumps(measurement), encoding="utf-8")

        # --- judge 実行 ---
        judge = args.judge
        if judge is None:
            if not args.sigil:
                return rejection("input", "sigilバイナリが見つからない（--sigil か環境変数SIGILで指定する）")
            judge = build_sigil_program(args.sigil, HERE / "judge.sigil", workdir)
        code, judged = run_json([judge, str(judge_spec_path), str(measurement_path)])
        judged["stage1"] = checker_out.get("stage1")
        return emit(judged, code)


if __name__ == "__main__":
    sys.exit(main())
