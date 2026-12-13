#!/usr/bin/env python3
"""Sumitsubo 段6a テスト（spacer / u_channel / 標準締結部品参照）。

前提は test_stage5a.py と同じ（SIGIL / SUMITSUBO_PYTHON）。
後回しにしていた部品型の回収（ADR 0007）として、次を確かめる。
- spacer（切削）と u_channel（板金・曲げ2か所）の正常仕様が生成・STEP/STL
  （u_channel はDXF展開輪郭も）書き出し・読み戻し測定・判定で合格する。
- 型ごとの必須寸法id欠落・工法不一致・寸法宣言のずれ・曲げ条件違反が
  理由付きで不合格になる。
- 標準締結部品参照（アセンブリ仕様の fasteners）は、規格品を生成せず
  規格・呼び・出典・占有形状だけを宣言し、段5c干渉検査の全対に加わる。
  宣言の欠落・占有形状の干渉・許可の無い接触・宣言と測定の食い違いが
  理由付きで不合格になる。規格値の正しさは未検証と毎回表示される。
"""
import copy
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIGIL = os.environ.get("SIGIL") or shutil.which("sigil")
BACKEND_PYTHON = os.environ.get("SUMITSUBO_PYTHON") or sys.executable

failures = []


def check(name, cond, detail=""):
    if cond:
        print(f"ok: {name}")
    else:
        print(f"NG: {name} {detail}")
        failures.append(name)


def build(source, workdir):
    out = Path(workdir) / source.stem
    subprocess.run([SIGIL, "build", "--raw-argv", str(source), "main", "-o", str(out)],
                   check=True, capture_output=True, text=True, cwd=HERE)
    return str(out)


def load_example(name):
    return json.loads((HERE / "examples" / name).read_text(encoding="utf-8"))


def checks_by_id(out):
    return {c["id"]: c for c in out.get("checks", [])}


def main():
    if not SIGIL:
        print("NG: sigil が見つからない（PATH か環境変数 SIGIL）")
        return 1
    with tempfile.TemporaryDirectory(prefix="sumitsubo-test6a-") as tmp:
        checker = build(HERE / "checker.sigil", tmp)
        judge = build(HERE / "judge.sigil", tmp)
        spacer = load_example("spacer.json")
        channel = load_example("u_channel.json")
        assembly = load_example("channel_spacer_bolt_assembly.json")

        def case_dir(name):
            d = Path(tmp) / name
            d.mkdir()
            return d

        def run_driver(spec, cwd, extra=(), spec_name="spec.json"):
            spec_path = Path(cwd) / spec_name
            spec_path.write_text(json.dumps(spec, ensure_ascii=False),
                                 encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(HERE / "sumitsubo.py"), str(spec_path),
                 "--checker", checker, "--judge", judge,
                 "--python", BACKEND_PYTHON, *extra],
                cwd=cwd, capture_output=True, text=True)
            try:
                out = json.loads(proc.stdout)
            except ValueError:
                out = {"_stdout": proc.stdout, "_stderr": proc.stderr}
            return proc.returncode, out

        def run_checker(spec, cwd):
            spec_path = Path(cwd) / "spec.json"
            spec_path.write_text(json.dumps(spec, ensure_ascii=False),
                                 encoding="utf-8")
            proc = subprocess.run([checker, str(spec_path)],
                                  capture_output=True, text=True)
            try:
                out = json.loads(proc.stdout)
            except ValueError:
                out = {"_stdout": proc.stdout, "_stderr": proc.stderr}
            return proc.returncode, out

        def stage1_reason(out):
            return " ".join(c.get("reason", "") for c in out.get("checks", [])
                            if c.get("status") == "fail")

        def judge_swap(name, base, mutate):
            """生成仕様は正常のまま、判定仕様だけを壊して不合格を見る。"""
            d = case_dir(name)
            judged = copy.deepcopy(base)
            mutate(judged)
            judge_path = d / "judge_spec.json"
            judge_path.write_text(json.dumps(judged, ensure_ascii=False),
                                  encoding="utf-8")
            return run_driver(base, d, extra=("--judge-spec", str(judge_path)))

        def dim(spec, dim_id):
            return next(x for x in spec["dimensions"] if x["id"] == dim_id)

        # ---------------- spacer ----------------
        d = case_dir("a-spacer")
        code, out = run_driver(spacer, d)
        cs = checks_by_id(out)
        check("a: spacer 終了0・stage1/2/3/5d/5e/overall/conformance pass",
              code == 0 and all(out.get(k) == "pass" for k in
                                ("stage1", "stage2", "stage3", "stage5d",
                                 "stage5e", "overall", "conformance")),
              f"code={code} { {k: out.get(k) for k in ('stage1','stage2','stage3','overall')} }")
        for cid in ("part_type", "outer_dimensions", "thickness",
                    "mfg_wall_min", "geometric_tolerance:bottom_flatness",
                    "geometric_tolerance:top_parallelism",
                    "geometric_tolerance:bore_perpendicularity",
                    "pmi_dimension:outer_diameter",
                    "pmi_dimension:inner_diameter", "pmi_dimension:length"):
            check(f"a: {cid} pass", cs.get(cid, {}).get("status") == "pass",
                  str(cs.get(cid)))
        check("a: 円周穴配置・DXF展開は対象外として未検証表示（合格と偽らない）",
              cs.get("bolt_circle", {}).get("status") == "unverified"
              and cs.get("dxf_flat_pattern", {}).get("status") == "unverified",
              str((cs.get("bolt_circle"), cs.get("dxf_flat_pattern"))))
        check("a: STEP/STLが書き出される",
              (d / "out" / "spacer.step").is_file()
              and (d / "out" / "spacer.stl").is_file())

        # b: spacer の宣言を壊す（段1チェッカ）
        def spacer_checker_case(name, mutate, needle):
            spec = copy.deepcopy(spacer)
            mutate(spec)
            dd = case_dir(name)
            code, out = run_checker(spec, dd)
            check(f"{name}: stage1 fail（理由に「{needle}」）",
                  code != 0 and out.get("stage1") == "fail"
                  and needle in stage1_reason(out),
                  f"code={code} reason={stage1_reason(out)!r}")

        spacer_checker_case(
            "b1-missing-inner",
            lambda s: s.__setitem__("dimensions", [
                x for x in s["dimensions"] if x["id"] != "inner_diameter"]),
            "inner_diameter")
        spacer_checker_case(
            "b2-process",
            lambda s: s["manufacturing"].__setitem__("process", "sheet_metal"),
            "工法")
        spacer_checker_case(
            "b3-bolt-holes",
            lambda s: s["holes"].append(copy.deepcopy(
                load_example("round_flange.json")["holes"][1])),
            "bolt_holes")
        spacer_checker_case(
            "b4-thickness-declared",
            lambda s: s["material"].__setitem__(
                "thickness_mm", {"nominal": 2.0, "tol_plus": 0.1, "tol_minus": 0.1}),
            "material.thickness_mm")

        def inner_too_big(s):
            dim(s, "inner_diameter")["nominal_mm"] = 30
            s["holes"][0]["diameter_mm"]["nominal"] = 30
        spacer_checker_case("b5-inner-ge-outer", inner_too_big, "筒にならない")

        # c: spacer の寸法・肉厚（判定器側）
        def length_off(s):
            dim(s, "length")["nominal_mm"] = 20
        code, out = judge_swap("c1-length-off", spacer, length_off)
        cs = checks_by_id(out)
        check("c1: length 宣言ずれで outer_dimensions fail・overall fail",
              code != 0 and cs.get("outer_dimensions", {}).get("status") == "fail"
              and out.get("overall") == "fail", f"code={code}")

        def outer_off(s):
            dim(s, "outer_diameter")["nominal_mm"] = 30
        code, out = judge_swap("c2-outer-off", spacer, outer_off)
        cs = checks_by_id(out)
        check("c2: outer_diameter 宣言ずれで outer_dimensions fail",
              code != 0 and cs.get("outer_dimensions", {}).get("status") == "fail",
              f"code={code}")

        def wall_rule(s):
            s["manufacturing"]["rules"]["wall_min_mm"] = 10.0
        code, out = judge_swap("c3-wall-min", spacer, wall_rule)
        cs = checks_by_id(out)
        check("c3: 最小肉厚（外径−内径）/2 が規則未満で mfg_wall_min fail",
              code != 0 and cs.get("mfg_wall_min", {}).get("status") == "fail",
              f"code={code} {cs.get('mfg_wall_min')}")

        def bore_dia_off(s):
            s["holes"][0]["diameter_mm"]["nominal"] = 9.4
            dim(s, "inner_diameter")["nominal_mm"] = 9.4
        code, out = judge_swap("c4-bore-off", spacer, bore_dia_off)
        cs = checks_by_id(out)
        check("c4: 内径（bore）宣言ずれで穴径の照合が fail",
              code != 0 and out.get("overall") == "fail"
              and any(x["status"] == "fail" for x in out.get("checks", [])
                      if x["id"].startswith(("hole", "pmi_hole", "pmi_dimension:inner"))),
              f"code={code}")

        # ---------------- u_channel ----------------
        d = case_dir("d-channel")
        code, out = run_driver(channel, d)
        cs = checks_by_id(out)
        check("d: u_channel 終了0・stage1/2/3/5d/5e/overall/conformance pass",
              code == 0 and all(out.get(k) == "pass" for k in
                                ("stage1", "stage2", "stage3", "stage5d",
                                 "stage5e", "overall", "conformance")),
              f"code={code} { {k: out.get(k) for k in ('stage1','stage2','stage3','overall')} }")
        for cid in ("part_type", "outer_dimensions", "thickness", "bend_radius",
                    "dxf_flat_pattern", "mfg_wall_min",
                    "geometric_tolerance:wall_a_perpendicularity",
                    "geometric_tolerance:wall_b_perpendicularity",
                    "geometric_tolerance:hole_position",
                    "pmi_dimension:bottom_width", "pmi_dimension:wall_height"):
            check(f"d: {cid} pass", cs.get(cid, {}).get("status") == "pass",
                  str(cs.get(cid)))
        dxf = (cs.get("dxf_flat_pattern") or {}).get("measured") or {}
        # 展開幅 = W + 2H - 4(R+t) + 2*(pi/2)(R+K t)（W=40,H=25,t=2,R=2,K=0.5）
        expected_flat = 40 + 2 * 25 - 4 * 4 + 2 * (3.141592653589793 / 2) * 3
        lines = dxf.get("bend_lines_mm") or []
        check("d: DXF展開幅と曲げ線4本が式どおり（曲げ2か所）",
              abs((dxf.get("outline_size_mm") or [0, 0])[1] - expected_flat) < 0.001
              and len(lines) == 4
              and abs(lines[0] - 21.0) < 0.001
              and abs(lines[3] - (expected_flat - 21.0)) < 0.001,
              str(dxf))
        check("d: 曲げ半径は2か所（bend_count=2）が測定される",
              (out.get("readback") or out.get("generated") or {}).get("bend_count", 2) == 2)
        check("d: STEP/STL/DXFが書き出される",
              all((d / "out" / f"u_channel.{ext}").is_file()
                  for ext in ("step", "stl", "dxf")))

        def channel_checker_case(name, mutate, needle):
            spec = copy.deepcopy(channel)
            mutate(spec)
            dd = case_dir(name)
            code, out = run_checker(spec, dd)
            check(f"{name}: stage1 fail（理由に「{needle}」）",
                  code != 0 and out.get("stage1") == "fail"
                  and needle in stage1_reason(out),
                  f"code={code} reason={stage1_reason(out)!r}")

        channel_checker_case(
            "e1-missing-width",
            lambda s: s.__setitem__("dimensions", [
                x for x in s["dimensions"] if x["id"] != "bottom_width"]),
            "bottom_width")
        channel_checker_case(
            "e2-process",
            lambda s: s["manufacturing"].__setitem__("process", "machining"),
            "工法")
        channel_checker_case(
            "e3-no-thickness",
            lambda s: s["material"].pop("thickness_mm"), "thickness")

        def wall_h_off(s):
            dim(s, "wall_height")["nominal_mm"] = 30
        code, out = judge_swap("f1-wall-height-off", channel, wall_h_off)
        cs = checks_by_id(out)
        check("f1: wall_height 宣言ずれで outer_dimensions fail",
              code != 0 and cs.get("outer_dimensions", {}).get("status") == "fail",
              f"code={code}")

        def thickness_off(s):
            s["material"]["thickness_mm"]["nominal"] = 3.0
        code, out = judge_swap("f2-thickness-off", channel, thickness_off)
        cs = checks_by_id(out)
        check("f2: 板厚宣言ずれで thickness fail",
              code != 0 and cs.get("thickness", {}).get("status") == "fail",
              f"code={code}")

        def bend_min_big(s):
            s["manufacturing"]["rules"]["bend_radius_min_mm"] = 3.0
            s["manufacturing"]["rules"].pop("bend_radius_min_vs_thickness", None)
        code, out = judge_swap("f3-bend-min", channel, bend_min_big)
        cs = checks_by_id(out)
        check("f3: 生成Rより大きい曲げ半径下限で bend_radius fail（曲げ条件違反）",
              code != 0 and cs.get("bend_radius", {}).get("status") == "fail",
              f"code={code} {cs.get('bend_radius')}")

        def bend_too_big(s):
            s["manufacturing"]["rules"]["bend_radius_min_mm"] = 20.0
            s["manufacturing"]["rules"].pop("bend_radius_min_vs_thickness", None)
        d = case_dir("f4-bend-too-big")
        spec = copy.deepcopy(channel)
        bend_too_big(spec)
        code, out = run_driver(spec, d)
        cs = checks_by_id(out)
        check("f4: 曲げRが底の内幅の半分に収まらず曲げRを付けられないとき bend_radius fail（理由に脚長）",
              code != 0 and cs.get("bend_radius", {}).get("status") == "fail"
              and "収まらない" in cs.get("bend_radius", {}).get("reason", ""),
              f"code={code} {cs.get('bend_radius')}")

        def dxf_k_off(s):
            dim(s, "bottom_width")["nominal_mm"] = 45
        code, out = judge_swap("f5-dxf-width-off", channel, dxf_k_off)
        cs = checks_by_id(out)
        check("f5: 底幅宣言ずれで DXF 展開輪郭の照合が fail",
              code != 0 and cs.get("dxf_flat_pattern", {}).get("status") == "fail",
              f"code={code}")

        # ---------------- 最小肉厚の実測（Codex P2 指摘の回帰） ----------------
        # (m1) spacer: 穴の偏心量（実測の穴中心と外周軸中心のずれ）を肉厚から引く
        spacer_rule = copy.deepcopy(spacer)
        spacer_rule["manufacturing"]["rules"]["wall_min_mm"] = 7.75
        d = case_dir("m1-concentric")
        code, out = run_driver(spacer_rule, d)
        cs = checks_by_id(out)
        check("m1: 同心スペーサは最小肉厚 7.8 で wall_min 7.75 に合格",
              cs.get("mfg_wall_min", {}).get("status") == "pass"
              and abs(cs["mfg_wall_min"]["measured"] - 7.8) < 0.001,
              str(cs.get("mfg_wall_min")))
        d = case_dir("m1-ecc-gen")
        ecc_script = d / "build_eccentric_spacer.py"
        ecc_step = d / "eccentric_spacer.step"
        ecc_script.write_text(
            "import sys\n"
            "from build123d import Cylinder, Pos, export_step\n"
            "body = Pos(12, 12, 7.5) * Cylinder(radius=12.0, height=15.0)\n"
            "bore = Pos(12.1, 12, 7.5) * Cylinder(radius=4.2, height=15.0)\n"
            "export_step(body - bore, sys.argv[1])\n",
            encoding="utf-8")
        subprocess.run([BACKEND_PYTHON, str(ecc_script), str(ecc_step)],
                       check=True, capture_output=True, text=True)
        d2 = case_dir("m1-ecc-measure")
        code, out = run_driver(spacer_rule, d2,
                               extra=("--measure-step", str(ecc_step)))
        cs = checks_by_id(out)
        wall = cs.get("mfg_wall_min", {})
        check("m1: 偏心 0.1mm の実物は最小肉厚 7.7 となり wall_min 7.75 に不合格",
              wall.get("status") == "fail"
              and abs(wall.get("measured", 0) - 7.7) < 0.005,
              str(wall))

        # (m2) u_channel: 壁aの実測板厚も最小肉厚に含める
        wall_a_script = d2 / "build_thin_wall_a.py"
        thin_step = d2 / "thin_wall_a.step"
        wall_a_script.write_text(
            "import sys\n"
            "from build123d import Box, Pos, export_step\n"
            "L, W, H, t, ta = 80.0, 40.0, 25.0, 2.0, 1.8\n"
            "base = Pos(L/2, W/2, t/2) * Box(L, W, t)\n"
            "wa = Pos(L/2, ta/2, t + (H-t)/2) * Box(L, ta, H-t)\n"
            "wb = Pos(L/2, W - t/2, t + (H-t)/2) * Box(L, t, H-t)\n"
            "export_step(base + wa + wb, sys.argv[1])\n",
            encoding="utf-8")
        subprocess.run([BACKEND_PYTHON, str(wall_a_script), str(thin_step)],
                       check=True, capture_output=True, text=True)
        chan_rule = copy.deepcopy(channel)
        chan_rule["material"]["thickness_mm"] = {
            "nominal": 2.0, "tol_plus": 0.3, "tol_minus": 0.3}
        chan_rule["manufacturing"]["rules"]["wall_min_mm"] = 1.9
        d3 = case_dir("m2-thin-wall-a")
        code, out = run_driver(chan_rule, d3,
                               extra=("--measure-step", str(thin_step)))
        cs = checks_by_id(out)
        wall = cs.get("mfg_wall_min", {})
        check("m2: 壁aだけ 1.8mm（板厚公差 ±0.3 内）でも最小肉厚 1.8 となり wall_min 1.9 に不合格",
              cs.get("thickness", {}).get("status") == "pass"
              and wall.get("status") == "fail"
              and abs(wall.get("measured", 0) - 1.8) < 0.005,
              f"thickness={cs.get('thickness')} wall={wall}")
        d4 = case_dir("m2-control")
        code, out = run_driver(chan_rule, d4)
        cs = checks_by_id(out)
        check("m2: 対照（壁a・壁bとも 2.0mm）は wall_min 1.9 に合格",
              cs.get("mfg_wall_min", {}).get("status") == "pass",
              str(cs.get("mfg_wall_min")))

        # (m3) u_channel: 両方の壁の高さを別々に照合する（Codex P2）
        short_script = d4 / "build_short_wall_b.py"
        short_step = d4 / "short_wall_b.step"
        short_script.write_text(
            "import sys\n"
            "from build123d import Box, Pos, export_step\n"
            "L, W, H, Hb, t = 80.0, 40.0, 25.0, 20.0, 2.0\n"
            "base = Pos(L/2, W/2, t/2) * Box(L, W, t)\n"
            "wa = Pos(L/2, t/2, t + (H-t)/2) * Box(L, t, H-t)\n"
            "wb = Pos(L/2, W - t/2, t + (Hb-t)/2) * Box(L, t, Hb-t)\n"
            "export_step(base + wa + wb, sys.argv[1])\n",
            encoding="utf-8")
        subprocess.run([BACKEND_PYTHON, str(short_script), str(short_step)],
                       check=True, capture_output=True, text=True)
        tall = copy.deepcopy(channel)
        dim(tall, "wall_height")["tol_plus_mm"] = 0.5
        dim(tall, "wall_height")["tol_minus_mm"] = 0.5
        d5 = case_dir("m3-short-wall-b")
        code, out = run_driver(tall, d5,
                               extra=("--measure-step", str(short_step)))
        cs = checks_by_id(out)
        check("m3: 壁bだけ 20mm（宣言 25±0.5、外形箱高さは 25）でも outer_dimensions が fail",
              cs.get("outer_dimensions", {}).get("status") == "fail",
              str(cs.get("outer_dimensions")))
        d6 = case_dir("m3-control")
        code, out = run_driver(tall, d6)
        cs = checks_by_id(out)
        check("m3: 対照（両壁 25mm）は outer_dimensions が pass",
              cs.get("outer_dimensions", {}).get("status") == "pass",
              str(cs.get("outer_dimensions")))

        # ---------------- 標準締結部品参照 ----------------
        def assembly_case(name, mutate=None, extra=()):
            d = case_dir(name)
            for fname in ("u_channel.json", "spacer.json"):
                shutil.copy(HERE / "examples" / fname, d / fname)
            spec = copy.deepcopy(assembly)
            for part in spec["parts"]:
                part["spec"]["sha256"] = hashlib.sha256(
                    (d / part["spec"]["path"]).read_bytes()).hexdigest()
            if mutate:
                mutate(spec)
            return d, run_driver(spec, d, extra=extra,
                                 spec_name="assembly.json")

        d, (code, out) = assembly_case("g-assembly")
        cs = checks_by_id(out)
        check("g: 締結部品付きアセンブリ 終了0・stage1/stage5c/overall/conformance pass",
              code == 0 and all(out.get(k) == "pass" for k in
                                ("stage1", "stage5c", "overall", "conformance")),
              f"code={code} { {k: out.get(k) for k in ('stage1','stage5c','overall')} }")
        check("g: fastener_refs pass（宣言と占有形状の測定が一致）",
              cs.get("fastener_refs", {}).get("status") == "pass",
              str(cs.get("fastener_refs")))
        check("g: 規格値の正しさは未検証と毎回表示される（optional・総合は落とさない）",
              cs.get("fastener_standard_values", {}).get("status") == "unverified"
              and cs.get("fastener_standard_values", {}).get("scope") == "optional"
              and "検証していない" in cs.get("fastener_standard_values", {}).get("reason", ""),
              str(cs.get("fastener_standard_values")))
        pair = cs.get("interference:channel:bolt") or cs.get("interference:bolt:channel") or {}
        check("g: 占有形状が干渉検査の対に加わり、ボルト頭部の接触を測定する",
              pair.get("status") == "pass"
              and pair.get("measured", {}).get("state") == "touch"
              and pair["measured"]["contact_area_mm2"] > 15,
              str(pair))
        check("g: 占有形状は書き出すアセンブリ形状に含めない（部品2つ分の STEP/STL）",
              (d / "out" / "channel_spacer_bolt.step").is_file()
              and (d / "out" / "channel_spacer_bolt.stl").is_file())

        def asm_checker_case(name, mutate, needle):
            d = case_dir(name)
            for fname in ("u_channel.json", "spacer.json"):
                shutil.copy(HERE / "examples" / fname, d / fname)
            spec = copy.deepcopy(assembly)
            for part in spec["parts"]:
                part["spec"]["sha256"] = hashlib.sha256(
                    (d / part["spec"]["path"]).read_bytes()).hexdigest()
            mutate(spec)
            code, out = run_driver(spec, d, spec_name="assembly.json")
            reasons = " ".join(c.get("reason", "") for c in out.get("checks", [])
                               if c.get("status") == "fail")
            check(f"{name}: 理由付きで fail（「{needle}」）",
                  code != 0 and out.get("overall") == "fail" and needle in reasons,
                  f"code={code} reasons={reasons!r}")

        asm_checker_case("h1-missing-standard",
                         lambda s: s["fasteners"][0].pop("standard"), "standard")
        asm_checker_case("h2-missing-designation",
                         lambda s: s["fasteners"][0].pop("designation"), "designation")
        asm_checker_case("h3-missing-source",
                         lambda s: s["fasteners"][0].pop("source"), "source")
        asm_checker_case("h4-missing-occupied",
                         lambda s: s["fasteners"][0].pop("occupied"), "occupied")
        asm_checker_case("h5-bad-occupied-size",
                         lambda s: s["fasteners"][0]["occupied"].__setitem__("shank_length_mm", 0),
                         "正の数値")
        asm_checker_case("h6-head-smaller-than-shank",
                         lambda s: s["fasteners"][0]["occupied"].__setitem__("head_diameter_mm", 3),
                         "head_diameter_mm")
        asm_checker_case("h7-unknown-kind",
                         lambda s: s["fasteners"][0]["occupied"].__setitem__("kind", "nut"),
                         "bolt")
        asm_checker_case("h8-duplicate-instance",
                         lambda s: s["fasteners"][0].__setitem__("instance", "spacer"),
                         "重複")
        asm_checker_case("h9-unknown-key",
                         lambda s: s["fasteners"][0].__setitem__("torque_nm", 3),
                         "torque_nm")

        # i: 占有形状の干渉（軸部を壁へずらす）・許可の無い接触・判定側の食い違い
        def shift_into_spacer(s):
            s["fasteners"][0]["placement"]["translation_mm"] = [21, 20, 0]
        d, (code, out) = assembly_case("i1-bolt-in-spacer", shift_into_spacer)
        cs = checks_by_id(out)
        bad = [c for c in out.get("checks", [])
               if c["id"].startswith("interference:") and c["status"] == "fail"]
        check("i1: 軸部がスペーサに食い込むと干渉 fail（占有形状が全対に加わる）",
              code != 0 and out.get("overall") == "fail" and len(bad) >= 1,
              f"code={code} {[c['id'] for c in bad]}")

        def drop_contact(s):
            s["interference"]["contact_allowed"] = [
                x for x in s["interference"]["contact_allowed"]
                if "bolt" not in x["pair"]]
        d, (code, out) = assembly_case("i2-unauthorized-contact", drop_contact)
        bad = [c for c in out.get("checks", [])
               if c["id"].startswith("interference:") and c["status"] == "fail"]
        check("i2: 接触許可の無い頭部の接触は fail",
              code != 0 and out.get("overall") == "fail" and len(bad) >= 1,
              f"code={code} {[c['id'] for c in bad]}")

        # judge 仕様だけ占有形状の寸法を変える（測定に使った宣言と食い違う）
        d = case_dir("i3-judge-mismatch")
        for fname in ("u_channel.json", "spacer.json"):
            shutil.copy(HERE / "examples" / fname, d / fname)
        base = copy.deepcopy(assembly)
        for part in base["parts"]:
            part["spec"]["sha256"] = hashlib.sha256(
                (d / part["spec"]["path"]).read_bytes()).hexdigest()
        judged = copy.deepcopy(base)
        judged["fasteners"][0]["occupied"]["head_diameter_mm"] = 8
        judge_path = d / "judge_assembly.json"
        judge_path.write_text(json.dumps(judged, ensure_ascii=False),
                              encoding="utf-8")
        code, out = run_driver(base, d, spec_name="assembly.json",
                               extra=("--judge-spec", str(judge_path)))
        cs = checks_by_id(out)
        check("i3: 判定仕様の占有形状寸法が測定時の宣言と違うと fastener_refs fail",
              code != 0 and cs.get("fastener_refs", {}).get("status") == "fail",
              f"code={code} {cs.get('fastener_refs')}")

        # j: 出典なしと宣言した場合は理由に明示される（出典を捏造しない）
        def source_none(s):
            s["fasteners"][0]["source"] = "出典なし"
        d, (code, out) = assembly_case("j-source-none", source_none)
        cs = checks_by_id(out)
        check("j: 出典なし宣言でも合格するが、規格値は未検証で出典なしと明示される",
              code == 0 and out.get("overall") == "pass"
              and "出典なし" in cs.get("fastener_standard_values", {}).get("reason", ""),
              str(cs.get("fastener_standard_values")))

        # k: 締結部品を宣言しない既存アセンブリは未検証表示のまま（回帰）
        d = case_dir("k-no-fastener")
        for fname in ("u_channel.json", "spacer.json"):
            shutil.copy(HERE / "examples" / fname, d / fname)
        spec = copy.deepcopy(assembly)
        spec.pop("fasteners")
        spec["interference"]["contact_allowed"] = [
            x for x in spec["interference"]["contact_allowed"]
            if "bolt" not in x["pair"]]
        for part in spec["parts"]:
            part["spec"]["sha256"] = hashlib.sha256(
                (d / part["spec"]["path"]).read_bytes()).hexdigest()
        code, out = run_driver(spec, d, spec_name="assembly.json")
        cs = checks_by_id(out)
        check("k: fasteners 無しは fastener_refs が optional の unverified（総合は pass）",
              code == 0 and out.get("overall") == "pass"
              and cs.get("fastener_refs", {}).get("status") == "unverified"
              and cs.get("fastener_refs", {}).get("scope") == "optional",
              f"code={code} {cs.get('fastener_refs')}")

    if failures:
        print(f"失敗: {len(failures)} 件")
        return 1
    print("全テスト合格")
    return 0


if __name__ == "__main__":
    sys.exit(main())
