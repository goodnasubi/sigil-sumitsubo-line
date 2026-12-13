#!/usr/bin/env python3
"""Sumitsubo 段5小段5fテスト（round_flange / stepped_shaft）。

前提は test_stage5a.py と同じ（SIGIL / SUMITSUBO_PYTHON）。
切削2型の正常仕様が生成・STEP/STL書き出し・読み戻し測定・判定で
合格すること、円周穴配置（PCD）・段径/段長さ・ISO 286はめあい・
位置度/同軸度が段5d/5eの仕組みで扱えること、シャフトとフランジの
アセンブリ正常例が段5c干渉検査を通ること、宣言を1つずつ壊した仕様が
理由付きで不合格になることを確かめる（ADR 0006 決定1・5・7・8）。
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
    with tempfile.TemporaryDirectory(prefix="sumitsubo-test5f-") as tmp:
        checker = build(HERE / "checker.sigil", tmp)
        judge = build(HERE / "judge.sigil", tmp)
        flange = load_example("round_flange.json")
        shaft = load_example("stepped_shaft.json")
        assembly = load_example("flange_shaft_assembly.json")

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

        def judge_swap(name, base, mutate):
            """生成仕様は正常のまま、判定仕様だけを壊して不合格を見る。"""
            d = case_dir(name)
            judged = copy.deepcopy(base)
            mutate(judged)
            judge_path = d / "judge_spec.json"
            judge_path.write_text(json.dumps(judged, ensure_ascii=False),
                                  encoding="utf-8")
            return run_driver(base, d, extra=("--judge-spec", str(judge_path)))

        # (a) フランジ正常系: 全段合格、PCD・はめあい・位置度・PMI往復。
        d = case_dir("a-flange")
        code, out = run_driver(flange, d)
        cs = checks_by_id(out)
        check("a: フランジ終了0・stage1/2/3/5d/5e/overall/conformance pass",
              code == 0 and all(out.get(k) == "pass" for k in
                                ("stage1", "stage2", "stage3", "stage5d",
                                 "stage5e", "overall", "conformance")),
              f"code={code} { {k: out.get(k) for k in ('stage1','stage2','stage3','stage5d','stage5e','overall')} }")
        for cid in ("part_type", "outer_dimensions", "thickness",
                    "hole_position", "hole_diameter", "bolt_circle",
                    "iso286_fit", "volume", "mass",
                    "geometric_tolerance:bolt_hole_position",
                    "geometric_tolerance:bore_perpendicularity",
                    "pmi_dimension:outer_diameter",
                    "pmi_dimension:flange_thickness",
                    "pmi_dimension:bore_diameter",
                    "pmi_hole_diameter:bore",
                    "pmi_hole_diameter:bolt_holes",
                    "pmi_datum:A",
                    "pmi_geometric_tolerance:bolt_hole_position",
                    "pmi_item_counts", "pmi_tolerance_sign"):
            check(f"a: {cid} pass", cs.get(cid, {}).get("status") == "pass",
                  str(cs.get(cid)))
        step_text = (d / "out" / "round_flange.step").read_text(
            encoding="utf-8", errors="replace")
        check("a: STEPはAP242でSTLも書き出される",
              "AP242_" in step_text
              and (d / "out" / "round_flange.stl").is_file())

        # (b) シャフト正常系: 段径/段長さ・はめあい・同軸度・PMI往復。
        d = case_dir("b-shaft")
        code, out = run_driver(shaft, d)
        cs = checks_by_id(out)
        check("b: シャフト終了0・stage1/2/3/5d/5e/overall/conformance pass",
              code == 0 and all(out.get(k) == "pass" for k in
                                ("stage1", "stage2", "stage3", "stage5d",
                                 "stage5e", "overall", "conformance")),
              f"code={code} { {k: out.get(k) for k in ('stage1','stage2','stage3','stage5d','stage5e','overall')} }")
        for cid in ("part_type", "outer_dimensions", "shaft_steps",
                    "iso286_fit", "volume", "mass",
                    "geometric_tolerance:step1_coaxiality",
                    "geometric_tolerance:step3_coaxiality",
                    "geometric_tolerance:end_perpendicularity",
                    "pmi_dimension:overall_length",
                    "pmi_step_diameter:step1", "pmi_step_length:step1",
                    "pmi_step_diameter:step2", "pmi_step_length:step2",
                    "pmi_step_diameter:step3", "pmi_step_length:step3",
                    "pmi_datum:A",
                    "pmi_geometric_tolerance:step1_coaxiality",
                    "pmi_geometric_tolerance:step3_coaxiality",
                    "pmi_item_counts", "pmi_tolerance_sign"):
            check(f"b: {cid} pass", cs.get(cid, {}).get("status") == "pass",
                  str(cs.get(cid)))
        check("b: 板厚は対象外として未検証表示（合格と偽らない）",
              cs.get("thickness", {}).get("status") == "unverified"
              and cs.get("thickness", {}).get("scope") == "optional",
              str(cs.get("thickness")))
        check("b: STEP/STLが書き出される",
              (d / "out" / "stepped_shaft.step").is_file()
              and (d / "out" / "stepped_shaft.stl").is_file())

        # (c) アセンブリ正常系: はめあい部は接触許可対の明示宣言で通る。
        def assembly_case(name, extra=()):
            d = case_dir(name)
            for fname in ("round_flange.json", "stepped_shaft.json"):
                shutil.copy(HERE / "examples" / fname, d / fname)
            spec = copy.deepcopy(assembly)
            for part in spec["parts"]:
                part["spec"]["sha256"] = hashlib.sha256(
                    (d / part["spec"]["path"]).read_bytes()).hexdigest()
            return d, run_driver(spec, d, extra=extra,
                                 spec_name="assembly.json")

        d, (code, out) = assembly_case("c-assembly")
        cs = checks_by_id(out)
        pair = cs.get("interference:flange:shaft") or \
            cs.get("interference:shaft:flange") or {}
        check("c: アセンブリ終了0・stage1/stage5c/overall/conformance pass",
              code == 0 and all(out.get(k) == "pass" for k in
                                ("stage1", "stage5c", "overall",
                                 "conformance")),
              f"code={code} { {k: out.get(k) for k in ('stage1','stage5c','overall')} }")
        check("c: 接触許可対は touch・接触面積と法線を測定して pass",
              pair.get("status") == "pass"
              and pair.get("measured", {}).get("state") == "touch"
              and pair["measured"]["contact_area_mm2"] >= 300
              and pair["measured"]["contact_normal"] == [0.0, 0.0, 1.0],
              str(pair))
        check("c: 面接触・同軸拘束 pass、部品単体適合は未検証表示",
              cs.get("constraint:collar_on_flange", {}).get("status") == "pass"
              and cs.get("constraint:bore_shaft_coaxial", {}).get("status") == "pass"
              and cs.get("part_conformance", {}).get("status") == "unverified",
              str({k: cs.get(k, {}).get("status") for k in cs}))
        check("c: アセンブリSTEP/STLが書き出される",
              (d / "out" / "flange_shaft.step").is_file()
              and (d / "out" / "flange_shaft.stl").is_file())
        _, (code2, out2) = assembly_case("c-assembly-noprune",
                                         extra=("--no-prune",))
        check("c: --no-prune でも同じく合格する",
              code2 == 0 and out2.get("stage5c") == "pass"
              and out2.get("overall") == "pass",
              f"code={code2} stage5c={out2.get('stage5c')}")

        # (d) 段1チェッカで弾く壊した宣言（理由付き不合格）。
        def checker_case(name, base, mutate, check_id, reason_part=None):
            d = case_dir(f"d-{name}")
            spec = copy.deepcopy(base)
            mutate(spec)
            code, out = run_checker(spec, d)
            cs = checks_by_id(out)
            entry = cs.get(check_id, {})
            ok = code == 1 and entry.get("status") == "fail"
            if reason_part:
                ok = ok and reason_part in entry.get("reason", "")
            check(f"d-{name}: 終了1・{check_id} fail（理由付き）", ok,
                  f"code={code} {entry}")

        def drop_dim(dim_id):
            def mutate(spec):
                spec["dimensions"] = [x for x in spec["dimensions"]
                                      if x["id"] != dim_id]
            return mutate

        checker_case("flange-missing-outer", flange,
                     drop_dim("outer_diameter"), "part_type", "outer_diameter")
        checker_case("shaft-missing-overall", shaft,
                     drop_dim("overall_length"), "part_type", "overall_length")
        checker_case("flange-process", flange,
                     lambda s: s["manufacturing"].update(process="sheet_metal"),
                     "part_type", "machining")
        checker_case("shaft-process", shaft,
                     lambda s: s["manufacturing"].update(process="sheet_metal"),
                     "part_type", "machining")

        def bolt_off_pcd(spec):
            spec["holes"][1]["centers_mm"][0][0] += 2.0
        checker_case("bolt-off-pcd", flange, bolt_off_pcd, "holes", "PCD")

        def bolt_uneven(spec):
            # PCD円周上だが等間隔でない位置へ移す
            spec["holes"][1]["centers_mm"][0] = [70, 40]
        checker_case("bolt-uneven", flange, bolt_uneven, "holes", "等間隔")

        def bolt_alternating_angles(spec):
            # 0°/60°/180°/240°: 重心と最近傍弦長はそろうが角度間隔が交互
            spec["holes"][1]["centers_mm"] = [
                [70, 40], [55, 65.980762], [10, 40], [25, 14.019238]]
        checker_case("bolt-alternating-angles", flange,
                     bolt_alternating_angles, "holes", "角度間隔")

        def bolt_edge_distance(spec):
            # 円周境界までの実距離は10mm（外形箱の端では約18.8mm）
            spec["holes"][1]["edge_distance_min_mm"] = 15
        checker_case("bolt-edge-distance", flange, bolt_edge_distance,
                     "holes", "円周境界")

        def step_length_sum(spec):
            spec["steps"][0]["length_mm"]["nominal"] = 26
        checker_case("step-length-sum", shaft, step_length_sum,
                     "shaft_steps", "長さ合計")

        def fit_unknown(spec):
            spec["steps"][0]["diameter_mm"]["fit"] = "z9"
        checker_case("fit-unknown", shaft, fit_unknown,
                     "shaft_steps", "対応範囲外")

        def deviation_rewrite(spec):
            spec["steps"][0]["diameter_mm"]["upper_deviation_mm"] = -0.006
        checker_case("deviation-rewrite", shaft, deviation_rewrite,
                     "shaft_steps", "ISO 286")

        def bore_fit_unsupported(spec):
            spec["holes"][0]["fit"] = "H8"
        checker_case("bore-fit-unsupported", flange, bore_fit_unsupported,
                     "holes", "対応範囲外")

        def position_value(spec):
            for tol in spec["geometric_tolerances"]:
                if tol["id"] == "bolt_hole_position":
                    tol["value_mm"] = 0.3
        checker_case("position-value", flange, position_value,
                     "geometric_tolerances", "2倍")

        def coaxiality_datum_plane(spec):
            spec["datums"][0]["feature"] = "shaft.face0"
        checker_case("coaxiality-datum-plane", shaft,
                     coaxiality_datum_plane, "geometric_tolerances", "軸")

        def flange_dxf(spec):
            spec["effects"]["writes"].append({"format": "dxf", "dir": "out/"})
        checker_case("flange-dxf", flange, flange_dxf, "part_type", "dxf")

        def shaft_holes(spec):
            spec["holes"] = [{
                "id": "extra", "centers_mm": [[15, 15]],
                "diameter_mm": {"nominal": 5, "tol_plus": 0.1,
                                "tol_minus": 0.0},
                "position_tol_mm": 0.1, "edge_distance_min_mm": 5}]
        checker_case("shaft-holes", shaft, shaft_holes, "holes", "stepped_shaft")

        # (e) 判定仕様だけをずらす（生成物との不一致を判定器が捕捉する）。
        def pcd_shift(spec):
            spec["holes"][1]["bolt_circle_diameter_mm"]["nominal"] = 62
        code, out = judge_swap("e-pcd", flange, pcd_shift)
        cs = checks_by_id(out)
        check("e-pcd: PCD宣言ずれは bolt_circle fail・overall fail",
              code == 1 and out.get("overall") == "fail"
              and cs.get("bolt_circle", {}).get("status") == "fail",
              f"code={code} {cs.get('bolt_circle')}")

        def step_length_shift(spec):
            spec["steps"][0]["length_mm"]["nominal"] = 20
            spec["steps"][2]["length_mm"]["nominal"] = 35
        code, out = judge_swap("e-step-length", shaft, step_length_shift)
        cs = checks_by_id(out)
        check("e-step-length: 段長さ宣言ずれは shaft_steps fail・overall fail",
              code == 1 and out.get("overall") == "fail"
              and cs.get("shaft_steps", {}).get("status") == "fail",
              f"code={code} {cs.get('shaft_steps')}")

        def step_diameter_shift(spec):
            # 基本寸法をずらす（偏差は同じ。測定段径が偏差帯の外になる）
            spec["steps"][0]["diameter_mm"]["nominal"] = 21
        code, out = judge_swap("e-step-diameter", shaft, step_diameter_shift)
        cs = checks_by_id(out)
        check("e-step-diameter: 段径宣言ずれは shaft_steps fail・overall fail",
              code == 1 and out.get("overall") == "fail"
              and cs.get("shaft_steps", {}).get("status") == "fail",
              f"code={code} {cs.get('shaft_steps')}")

        def step_z0_within_tol(spec):
            # 段長さ公差内のずれ（25.05/14.95）では開始位置も適合とする
            spec["steps"][0]["length_mm"]["nominal"] = 25.05
            spec["steps"][1]["length_mm"]["nominal"] = 14.95
        code, out = judge_swap("e-step-z0", shaft, step_z0_within_tol)
        cs = checks_by_id(out)
        check("e-step-z0: 段長さ公差内の開始位置ずれは shaft_steps pass",
              cs.get("shaft_steps", {}).get("status") == "pass",
              f"code={code} {cs.get('shaft_steps')}")

        def fit_deviation_shift(spec):
            spec["steps"][0]["diameter_mm"]["upper_deviation_mm"] = -0.006
        code, out = judge_swap("e-fit-deviation", shaft, fit_deviation_shift)
        cs = checks_by_id(out)
        check("e-fit-deviation: 偏差の書き換えは iso286_fit fail・overall fail",
              code == 1 and out.get("overall") == "fail"
              and cs.get("iso286_fit", {}).get("status") == "fail",
              f"code={code} {cs.get('iso286_fit')}")

        def position_center_shift(spec):
            spec["holes"][1]["centers_mm"][0][0] += 1.0
        code, out = judge_swap("e-position", flange, position_center_shift)
        cs = checks_by_id(out)
        check("e-position: 穴中心宣言ずれは位置度 fail・overall fail",
              code == 1 and out.get("overall") == "fail"
              and cs.get("geometric_tolerance:bolt_hole_position", {})
              .get("status") == "fail",
              f"code={code} {cs.get('geometric_tolerance:bolt_hole_position')}")

        def bolt_alternating_shift(spec):
            spec["holes"][1]["centers_mm"] = [
                [70, 40], [55, 65.980762], [10, 40], [25, 14.019238]]
        code, out = judge_swap("e-bolt-angles", flange,
                               bolt_alternating_shift)
        cs = checks_by_id(out)
        check("e-bolt-angles: 角度間隔の交互配置は bolt_circle fail・overall fail",
              code == 1 and out.get("overall") == "fail"
              and cs.get("bolt_circle", {}).get("status") == "fail",
              f"code={code} {cs.get('bolt_circle')}")

        def bolt_edge_shift(spec):
            spec["holes"][1]["edge_distance_min_mm"] = 15
        code, out = judge_swap("e-bolt-edge", flange, bolt_edge_shift)
        cs = checks_by_id(out)
        check("e-bolt-edge: 円周境界への端距離不足は hole_edge_distance fail・overall fail",
              code == 1 and out.get("overall") == "fail"
              and cs.get("hole_edge_distance", {}).get("status") == "fail",
              f"code={code} {cs.get('hole_edge_distance')}")

        def coaxiality_datum_shift(spec):
            spec["datums"][0]["feature"] = "shaft.face0"
        code, out = judge_swap("e-coaxiality", shaft, coaxiality_datum_shift)
        cs = checks_by_id(out)
        check("e-coaxiality: 同軸度データムを平面にすると fail・overall fail",
              code == 1 and out.get("overall") == "fail"
              and cs.get("geometric_tolerance:step1_coaxiality", {})
              .get("status") == "fail",
              f"code={code} {cs.get('geometric_tolerance:step1_coaxiality')}")

        # (f) 既存STEP測定: 段長さが宣言公差内でずれた実物でも
        #     段境界面を実測境界で特定し、段・幾何公差検査が通る。
        d = case_dir("f-measure-variant")
        variant = copy.deepcopy(shaft)
        variant["steps"][0]["length_mm"]["nominal"] = 25.05
        variant["steps"][1]["length_mm"]["nominal"] = 14.95
        code, out = run_driver(variant, d)
        step_path = d / "out" / "stepped_shaft.step"
        check("f: 公差内ずれの変種シャフトが生成できる",
              code == 0 and step_path.is_file(), f"code={code}")
        d2 = case_dir("f-measure")
        code, out = run_driver(shaft, d2,
                               extra=("--measure-step", str(step_path)))
        cs = checks_by_id(out)
        named = [x.get("name") for x in out.get("named_features", [])]
        check("f: 実測境界で shaft.face1 を特定し shaft_steps・同軸度・端面直角度が pass",
              "shaft.face1" in named
              and cs.get("shaft_steps", {}).get("status") == "pass"
              and cs.get("geometric_tolerance:step1_coaxiality", {})
              .get("status") == "pass"
              and cs.get("geometric_tolerance:end_perpendicularity", {})
              .get("status") == "pass",
              f"code={code} named={named} "
              f"shaft_steps={cs.get('shaft_steps')}")

    if failures:
        print(f"失敗: {len(failures)} 件")
        return 1
    print("全テスト合格")
    return 0


if __name__ == "__main__":
    sys.exit(main())
