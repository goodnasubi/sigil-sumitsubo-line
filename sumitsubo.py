#!/usr/bin/env python3
"""Sumitsubo 段2・段3・段5b・段5c・段5d・段5e・段5f 駆動 CLI（薄い駆動部）。

仕様 JSON（part_type: l_bracket / flat_panel / u_channel / spacer / round_flange /
stepped_shaft）から部品を生成し、STEP/STL/DXF を宣言フォルダへ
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
     仕様に pmi 宣言がある場合だけ、寸法公差・幾何公差・データム・
     材料・検証特性を AP242 意味的PMIとして書き出し、読み戻して
     judge.sigil が項目ごとに照合する（段5e、ADR 0006 決定7・
     未決定事項3の決定。部品のpmi・アセンブリのap242がそれぞれ未宣言なら AP214 のまま）。
     注記自由文と図形PMIは書けず、要求された場合は未検証になる。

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
  --no-prune   アセンブリ干渉検査の前段の絞り込みをしない。

アセンブリ仕様（schema: sumitsubo-assembly-v1、段5c）を渡した場合は、
段1チェッカ（アセンブリ仕様）→ 効果境界 → 部品仕様・外部STEPの
SHA-256照合（不一致は生成前に弾く）→ 部品ごとの段1チェッカ →
worker.py assembly（配置・全部品対の干渉測定・拘束測定）→
judge.sigil（干渉・拘束の判定）の順に実行し、stage5c / overall /
conformance を JSON で出す。参照パスはアセンブリ仕様ファイルのある
フォルダからの相対パスで、読み取りは effects.reads の宣言
（spec / parts / external_step / materials）の範囲に限る。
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
    "round_flange": ("outer_diameter", "flange_thickness", "bore_diameter"),
    "stepped_shaft": ("overall_length",),
    "u_channel": ("length", "bottom_width", "wall_height"),
    "spacer": ("outer_diameter", "inner_diameter", "length"),
}
PART_PROCESSES = {
    "l_bracket": "sheet_metal",
    "flat_panel": "sheet_metal",
    "round_flange": "machining",
    "stepped_shaft": "machining",
    "u_channel": "sheet_metal",
    "spacer": "machining",
}


def supported_shape_problems(spec):
    """対応形状（板金2型・切削2型、外形箱の角原点）かどうかを確かめる。

    切削型（段5f）は軸を z 方向とし、原点は外形箱の角（中心は
    最大径/2, 最大径/2、z=0 が底面・端面）とする。
    """
    problems = []
    part_type = spec.get("part_type")
    if part_type not in PART_TYPES:
        problems.append(f"part_type が未指定か未知の部品型: {part_type!r}"
                        "（明示必須。l_bracket / flat_panel / u_channel / "
                        "round_flange / stepped_shaft / spacer）")
    process = spec.get("manufacturing", {}).get("process")
    if part_type in PART_PROCESSES and process != PART_PROCESSES[part_type]:
        problems.append(
            f"part_type {part_type} の工法は {PART_PROCESSES[part_type]}"
            f" でなければならない: {process!r}（対応外）")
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
    if part_type in ("l_bracket", "flat_panel", "u_channel"):
        thickness = spec.get("material", {}).get("thickness_mm", {}).get("nominal")
        if thickness is None:
            problems.append("material.thickness_mm.nominal が宣言に無い（対応外）")
    if part_type in ("round_flange", "stepped_shaft", "spacer"):
        writes = spec.get("effects", {}).get("writes", []) or []
        if any(isinstance(w, dict) and w.get("format") == "dxf" for w in writes):
            problems.append("切削型に dxf（板金展開輪郭）は宣言できない（対応外）")
    if part_type == "round_flange":
        hole_ids = [h.get("id") for h in spec.get("holes", []) or []
                    if isinstance(h, dict)]
        for gid in ("bore", "bolt_holes"):
            if gid not in hole_ids:
                problems.append(f"round_flange の必須穴グループ {gid} が宣言に無い（対応外）")
    if part_type == "spacer":
        hole_ids = [h.get("id") for h in spec.get("holes", []) or []
                    if isinstance(h, dict)]
        if "bore" not in hole_ids:
            problems.append("spacer の必須穴グループ bore が宣言に無い（対応外）")
        if "bolt_holes" in hole_ids:
            problems.append("spacer に円周穴 bolt_holes は宣言できない（対応外）")
    if part_type == "stepped_shaft":
        steps = spec.get("steps")
        if not isinstance(steps, list) or len(steps) < 2:
            problems.append("stepped_shaft の steps（2段以上）が宣言に無い（対応外）")
    return problems


def catalog_ref(spec):
    ref = spec.get("material", {}).get("catalog")
    return ref if isinstance(ref, dict) else None


def generation_params(spec, resolved_catalog=None, force_pmi=False):
    holes = []
    for h in spec.get("holes", []) or []:
        holes.append({
            "id": h.get("id"),
            "centers_mm": h.get("centers_mm", []),
            "diameter_mm": h.get("diameter_mm", {}).get("nominal"),
        })
    rules = spec.get("manufacturing", {}).get("rules", {}) or {}
    part_type = spec.get("part_type")
    # 生成半径は宣言下限の最大値。関係制約だけの宣言でも板厚分を付ける。
    # flat_panel と切削型は曲げなしのため常に0。
    bend_radius = 0
    if part_type in ("l_bracket", "u_channel"):
        bend_radius = rules.get("bend_radius_min_mm") or 0
        if rules.get("bend_radius_min_vs_thickness"):
            bend_radius = max(bend_radius,
                              spec["material"]["thickness_mm"]["nominal"])
    steps = []
    if part_type == "flat_panel":
        length_mm = dim_nominal(spec, "length")
        width_mm = dim_nominal(spec, "width")
        height_mm = None
        thickness_mm = spec["material"]["thickness_mm"]["nominal"]
    elif part_type == "u_channel":
        # 軸規約は l_bracket と同じ（x=length、y=幅、z=高さ）。底板の幅は
        # bottom_width（外側寸法）、壁は y の両端（段6a）。
        length_mm = dim_nominal(spec, "length")
        width_mm = dim_nominal(spec, "bottom_width")
        height_mm = dim_nominal(spec, "wall_height")
        thickness_mm = spec["material"]["thickness_mm"]["nominal"]
    elif part_type == "spacer":
        # 軸は z、中心は (outer_diameter/2, outer_diameter/2)。内径は
        # 穴グループ bore の径で与え、長さは z 方向（段6a）。
        length_mm = width_mm = dim_nominal(spec, "outer_diameter")
        height_mm = thickness_mm = dim_nominal(spec, "length")
    elif part_type == "round_flange":
        # 軸は z、中心は (outer_diameter/2, outer_diameter/2)。
        length_mm = width_mm = dim_nominal(spec, "outer_diameter")
        height_mm = thickness_mm = dim_nominal(spec, "flange_thickness")
    elif part_type == "stepped_shaft":
        # 軸は z、中心は (最大段径/2, 最大段径/2)。段径ははめあい
        # 偏差帯の中点で生成する（基本寸法そのものは帯の外にあり得る）。
        z = 0.0
        max_dia = 0.0
        for st in spec.get("steps", []) or []:
            dia = st.get("diameter_mm", {}) or {}
            length = st.get("length_mm", {}) or {}
            nominal = dia.get("nominal")
            upper = dia.get("upper_deviation_mm")
            lower = dia.get("lower_deviation_mm")
            generated_dia = nominal + (upper + lower) / 2.0
            steps.append({
                "id": st.get("id"),
                "diameter_mm": generated_dia,
                "nominal_mm": nominal,
                "length_mm": length.get("nominal"),
                "z_min_mm": z,
                "z_max_mm": z + length.get("nominal"),
            })
            z += length.get("nominal")
            max_dia = max(max_dia, nominal)
        length_mm = width_mm = max_dia
        height_mm = dim_nominal(spec, "overall_length")
        thickness_mm = height_mm
    else:
        length_mm = dim_nominal(spec, "flange_length")
        width_mm = dim_nominal(spec, "flange_width")
        height_mm = dim_nominal(spec, "height")
        thickness_mm = spec["material"]["thickness_mm"]["nominal"]
    # K係数: カタログ参照仕様は解決済みの場合にだけカタログ値を使い、
    # 解決できていなければ null（DXFを書かない）。非参照仕様は従来近似0.5。
    # flat_panel と切削型は曲げなしのため null。
    if part_type in ("flat_panel", "round_flange", "stepped_shaft", "spacer"):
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
    params = {
        "part_type": part_type,
        "length_mm": length_mm,
        "width_mm": width_mm,
        "height_mm": height_mm,
        "thickness_mm": thickness_mm,
        "bend_radius_mm": bend_radius,
        "k_factor": k_factor,
        "density_g_cm3": density,
        "material_catalog": ({"id": ref.get("id"), "version": ref.get("version")}
                             if ref else None),
        "holes": holes,
        "steps": steps,
        "keepout_box_mm": spec.get("clearance", {}).get("keepout_box_mm"),
    }
    # 段5e / 段6j: pmi 宣言がある場合、またはアセンブリの ap242.part_pmi:true 指定時だけ
    # 宣言の写しをワーカーへ渡す。宣言が無い仕様の生成パラメータは従来どおり（AP214）で変えない。
    pmi_decl = spec.get("pmi")
    if isinstance(pmi_decl, dict) or force_pmi:
        pmi_obj = pmi_decl if isinstance(pmi_decl, dict) else {}
        params["pmi"] = {
            "dimensions": spec.get("dimensions", []) or [],
            "thickness": (spec.get("material", {}).get("thickness_mm")
                          if part_type in ("l_bracket", "flat_panel", "u_channel") else None),
            "holes": spec.get("holes", []) or [],
            "steps": spec.get("steps", []) or [],
            "datums": spec.get("datums", []) or [],
            "geometric_tolerances":
                spec.get("geometric_tolerances", []) or [],
            "material": {
                "name": spec.get("material", {}).get("name"),
                "density_g_cm3": density,
            },
            "notes": pmi_obj.get("notes", []) or [],
            "graphical": bool(pmi_obj.get("graphical", False)),
        }
    return params



ASSEMBLY_SCHEMA = "sumitsubo-assembly-v1"


def is_assembly_spec(spec):
    return isinstance(spec, dict) and spec.get("schema") == ASSEMBLY_SCHEMA


def assembly_rejection(check_id, reason, stage1="pass", checks=None):
    """アセンブリ生成へ進まない場合の最終 JSON（stage5c fail）。"""
    if checks is None:
        checks = [{
            "id": check_id, "status": "fail", "scope": "stage5c",
            "measured": None, "declared": None, "reason": reason,
        }]
    return emit({
        "stage1": stage1,
        "checks": checks,
        "stage2": None, "stage3": None, "stage5c": "fail",
        "overall": "fail", "conformance": "fail",
        "conformance_reason": reason,
        "part_conformance": "unverified",
    }, 1)


def declared_file(spec_dir, rel_path, what):
    """アセンブリ仕様からの相対パスで参照ファイルを開く前の検査。

    絶対パスとシンボリックリンクは受け付けない（宣言された読み取りの
    範囲を、リンク先の差し替えで広げないため）。
    """
    if not isinstance(rel_path, str) or not rel_path or Path(rel_path).is_absolute():
        raise ValueError(f"{what} のパスが相対パスでない: {rel_path!r}")
    target = spec_dir / rel_path
    if target.is_symlink() or not target.is_file():
        raise ValueError(f"{what} が見つからない（またはシンボリックリンク）: {rel_path}")
    return target


def run_assembly(args, spec, spec_path, workdir):
    """段5c: アセンブリ仕様の検査・参照解決・生成・干渉判定。

    流れ: 段1チェッカ（アセンブリ仕様）→ 効果境界 → 部品仕様と外部STEPの
    ハッシュ照合（生成前に弾く）→ 部品ごとの段1チェッカ → worker.py
    （配置・対測定・拘束測定）→ judge.sigil（干渉・拘束の判定）。
    参照パスはアセンブリ仕様ファイルのあるフォルダからの相対パス。
    """
    if args.measure_step:
        return assembly_rejection(
            "input", "--measure-step はアセンブリ仕様には使えない")
    spec_dir = spec_path.resolve().parent
    checker = args.checker
    if checker is None:
        if not args.sigil:
            return assembly_rejection(
                "input", "sigilバイナリが見つからない（--sigil か環境変数SIGILで指定する）",
                stage1="fail")
        checker = build_sigil_program(args.sigil, HERE / "checker.sigil", workdir)
    declared_writes = spec.get("effects", {}).get("writes", []) or []
    requested = args.formats or [w.get("format") for w in declared_writes
                                  if isinstance(w, dict)]
    requested = [f for f in requested if isinstance(f, str)]
    checker_argv = [checker, str(spec_path),
                    "--require-read", "spec", "--require-read", "parts"]
    if spec.get("external"):
        checker_argv += ["--require-read", "external_step"]
    for fmt in requested:
        checker_argv += ["--require-write", fmt]
    code, checker_out = run_json(checker_argv)
    if code != 0 or checker_out.get("stage1") == "fail":
        return assembly_rejection(
            "stage1", "段1チェッカ（アセンブリ仕様）が不合格のため生成へ進まない",
            stage1=checker_out.get("stage1") or "fail",
            checks=checker_out.get("checks", []))

    effects = spec.get("effects", {})
    if effects.get("network") != "none":
        return assembly_rejection(
            "effects_boundary",
            "effects.network が none でないため生成へ進まない（承認境界）")
    if effects.get("machine_send") is not False:
        return assembly_rejection(
            "effects_boundary",
            "effects.machine_send が false でないため生成へ進まない（承認境界）")
    reads_declared = effects.get("reads", []) or []
    declared = {}
    for w in declared_writes:
        if isinstance(w, dict):
            declared.setdefault(w.get("format"), w.get("dir"))
    name = spec.get("name", "assembly")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", name or ""):
        return assembly_rejection("input", f"アセンブリ名がファイル名に使えない: {name!r}")
    outputs = []
    for fmt in requested:
        if fmt not in declared:
            return assembly_rejection(
                "effects_boundary", f"宣言されていない書き出し形式: {fmt}")
        declared_dir = declared[fmt]
        if args.out_dir is not None:
            want = Path(args.out_dir)
            have = Path(declared_dir)
            if want.is_absolute() or want.resolve() != (Path.cwd() / have).resolve():
                return assembly_rejection(
                    "effects_boundary",
                    f"宣言フォルダ外への書き出し要求: {args.out_dir}（宣言は {declared_dir}）")
        out_path = Path.cwd() / declared_dir / f"{name}.{fmt}"
        if (Path.cwd() / declared_dir).resolve() not in out_path.resolve().parents:
            return assembly_rejection(
                "effects_boundary", f"書き出し先が宣言フォルダの外である: {out_path}")
        outputs.append({"format": fmt, "path": str(out_path)})

    # --- 部品仕様の解決（ハッシュ不一致は生成前に弾く） ---
    worker_instances = []
    instance_meta = {}
    for part in spec.get("parts", []):
        instance = part["instance"]
        ref = part["spec"]
        try:
            part_path = declared_file(spec_dir, ref.get("path"),
                                      f"部品仕様（{instance}）")
            part_bytes = part_path.read_bytes()
        except (ValueError, OSError) as e:
            return assembly_rejection("assembly_part_spec", str(e))
        digest = hashlib.sha256(part_bytes).hexdigest()
        if digest != ref.get("sha256"):
            return assembly_rejection(
                "assembly_part_spec_hash",
                f"部品仕様のSHA-256が宣言と一致しないため生成へ進まない: {instance}"
                f"（宣言 {ref.get('sha256')}、実際 {digest}）")
        try:
            part_spec = json.loads(part_bytes.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as e:
            return assembly_rejection(
                "assembly_part_spec", f"部品仕様JSONを読めない: {instance}: {e}")
        if part_spec.get("name") != ref.get("name") \
                or part_spec.get("version") != ref.get("version"):
            return assembly_rejection(
                "assembly_part_spec",
                f"部品仕様の名前・版が参照宣言と一致しない: {instance}")
        part_checker_argv = [checker, str(part_path), "--require-read", "spec"]
        ref_catalog = catalog_ref(part_spec)
        part_reads = part_spec.get("effects", {}).get("reads", []) or []
        if ref_catalog is not None and "materials" in part_reads:
            if "materials" not in reads_declared:
                return assembly_rejection(
                    "effects_boundary",
                    "部品が材料カタログを参照しているのに、アセンブリ仕様の"
                    "effects.reads に materials が宣言されていない")
            part_checker_argv += ["--materials", args.materials]
        code, part_checker_out = run_json(part_checker_argv)
        if code != 0 or part_checker_out.get("stage1") == "fail":
            return assembly_rejection(
                "stage1",
                f"部品仕様の段1チェッカが不合格のため生成へ進まない: {instance}",
                stage1=part_checker_out.get("stage1") or "fail",
                checks=part_checker_out.get("checks", []))
        resolved_catalog = None
        if ref_catalog is not None:
            resolved_catalog = part_checker_out.get("material_catalog")
            if not isinstance(resolved_catalog, dict) \
                    or not resolved_catalog.get("resolved"):
                return assembly_rejection(
                    "material_catalog",
                    f"材料カタログを解決できていないため生成へ進まない: {instance}")
            try:
                catalog_bytes = Path(args.materials).read_bytes()
            except OSError as e:
                return assembly_rejection(
                    "material_catalog",
                    f"材料カタログが無いか読めない: {args.materials}: {e}")
            resolved_catalog = dict(resolved_catalog)
            resolved_catalog["sha256"] = hashlib.sha256(catalog_bytes).hexdigest()
            resolved_catalog["catalog_file"] = Path(args.materials).name
        problems = supported_shape_problems(part_spec)
        if problems:
            return assembly_rejection(
                "supported_shape",
                f"{instance}: " + "；".join(problems))
        part_pmi_ap242 = (isinstance(spec.get("ap242"), dict)
                          and spec["ap242"].get("part_pmi") is True)
        worker_instances.append({
            "instance": instance,
            "kind": "part",
            "params": generation_params(
                part_spec, resolved_catalog, force_pmi=part_pmi_ap242),
            "placement": part["placement"],
        })
        instance_meta[instance] = {
            "part_spec": {
                "path": ref.get("path"), "name": ref.get("name"),
                "version": ref.get("version"), "sha256": digest,
                "bytes": len(part_bytes),
            },
            "material_catalog": resolved_catalog,
        }

    # --- 外部STEP keepout の解決（未宣言読み取りは段1で弾き済み） ---
    for ext in spec.get("external", []) or []:
        instance = ext["instance"]
        ref = ext["step"]
        try:
            step_path = declared_file(spec_dir, ref.get("path"),
                                      f"外部STEP（{instance}）")
            step_bytes = step_path.read_bytes()
        except (ValueError, OSError) as e:
            return assembly_rejection("assembly_external_step", str(e))
        digest = hashlib.sha256(step_bytes).hexdigest()
        if digest != ref.get("sha256"):
            return assembly_rejection(
                "assembly_external_step_hash",
                f"外部STEPのSHA-256が宣言と一致しないため生成へ進まない: {instance}"
                f"（宣言 {ref.get('sha256')}、実際 {digest}）")
        worker_instances.append({
            "instance": instance,
            "kind": "external_step",
            "step_path": str(step_path.resolve()),
            "placement": ext["placement"],
        })
        instance_meta[instance] = {
            "external_step": {
                "path": ref.get("path"), "sha256": digest,
                "bytes": len(step_bytes),
            },
        }

    for entry in spec.get("fasteners", []) or []:
        worker_instances.append({
            "instance": entry["instance"],
            "kind": "fastener",
            "occupied": entry["occupied"],
            "placement": entry["placement"],
        })
        instance_meta[entry["instance"]] = {"fastener": {
            "standard": entry.get("standard"),
            "designation": entry.get("designation"),
            "source": entry.get("source"),
            "occupied": entry["occupied"],
        }}

    for entry in spec.get("keepout_boxes", []) or []:
        worker_instances.append({
            "instance": entry["instance"],
            "kind": "keepout_box",
            "box_mm": entry["box_mm"],
        })
        instance_meta[entry["instance"]] = {"box_mm": entry["box_mm"]}

    # --- worker 起動（配置・対測定・拘束測定を1起動に束ねる） ---
    request = {
        "name": name,
        "instances": worker_instances,
        "interference": spec.get("interference", {}),
        "constraints": spec.get("constraints", []) or [],
        "prune": not args.no_prune,
        "outputs": outputs,
    }
    if "ap242" in spec:
        request["ap242"] = spec["ap242"]
        for inst in worker_instances:
            if inst["kind"] == "fastener":
                meta = instance_meta[inst["instance"]]["fastener"]
                inst["reference"] = {k: meta[k] for k in (
                    "standard", "designation", "source", "occupied")}
            if inst["kind"] == "part":
                ref = instance_meta[inst["instance"]]["part_spec"]
                inst["spec"] = {k: ref[k] for k in ("path", "name", "version", "sha256")}
    request_path = Path(workdir) / "assembly-request.json"
    request_path.write_text(json.dumps(request), encoding="utf-8")
    _, measurement = run_json(
        [args.python, str(HERE / "worker.py"), "assembly",
         "--request", str(request_path)])
    if isinstance(measurement, dict):
        for inst in measurement.get("instances", []) or []:
            meta = instance_meta.get(inst.get("instance"))
            if meta:
                inst.update(meta)
    measurement_path = Path(workdir) / "assembly-measurement.json"
    measurement_path.write_text(json.dumps(measurement), encoding="utf-8")

    judge = args.judge
    if judge is None:
        if not args.sigil:
            return assembly_rejection(
                "input", "sigilバイナリが見つからない（--sigil か環境変数SIGILで指定する）")
        judge = build_sigil_program(args.sigil, HERE / "judge.sigil", workdir)
    judge_spec_path = Path(args.judge_spec) if args.judge_spec else spec_path
    code, judged = run_json([judge, str(judge_spec_path), str(measurement_path)])
    judged["stage1"] = checker_out.get("stage1")
    return emit(judged, code)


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
    ap.add_argument("--no-prune", action="store_true",
                    help="アセンブリ干渉検査の前段の絞り込みをしない（全対を詳細測定）")
    args = ap.parse_args(argv)

    spec_path = Path(args.spec)
    try:
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
    except Exception as e:
        return rejection("input", f"仕様JSONを読めない: {e}")
    judge_spec_path = Path(args.judge_spec) if args.judge_spec else spec_path

    if is_assembly_spec(spec):
        with tempfile.TemporaryDirectory(prefix="sumitsubo-") as workdir:
            return run_assembly(args, spec, spec_path, workdir)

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
            # 名前つき形状要素の特定（段5d）には部品型と穴グループが要る。
            if spec.get("part_type"):
                worker_argv += ["--part-type", spec["part_type"]]
            gen_params = generation_params(spec, resolved_catalog)
            hole_groups = gen_params["holes"]
            if hole_groups:
                worker_argv += ["--holes", json.dumps(hole_groups)]
            if gen_params.get("steps"):
                worker_argv += ["--steps", json.dumps(gen_params["steps"])]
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
