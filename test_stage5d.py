#!/usr/bin/env python3
"""Sumitsubo 段5小段5dテスト（datums／geometric_tolerances）。

前提は test_stage5a.py と同じ（SIGIL / SUMITSUBO_PYTHON）。
正常仕様での合格と、宣言を1つずつ壊した仕様での理由付き不合格を確かめる。
未決定事項1の決定: モデル上検査（付着先・データムの種類適合、公称幾何
関係）は必須集合（scope=stage5d）で、不合格なら総合も fail。現物が
公差内かは製造後検査の領域として scope=optional の unverified で明示し、
総合判定は落とさない。
未決定事項6の決定: 位置度と holes[].position_tol_mm を両方宣言した
場合は等価（value_mm = 2×position_tol_mm）でなければならない。
"""
import copy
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
                   check=True, capture_output=True, text=True)
    return str(out)


def load_example(name):
    return json.loads((HERE / "examples" / name).read_text(encoding="utf-8"))


def run_driver(spec, cwd, checker, judge, extra=()):
    spec_path = Path(cwd) / "spec.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(HERE / "sumitsubo.py"), str(spec_path),
         "--checker", checker, "--judge", judge, "--python", BACKEND_PYTHON,
         *extra],
        cwd=cwd, capture_output=True, text=True)
    try:
        out = json.loads(proc.stdout)
    except ValueError:
        out = {"_stdout": proc.stdout, "_stderr": proc.stderr}
    return proc.returncode, out


def run_checker(spec, cwd, checker):
    spec_path = Path(cwd) / "spec.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    proc = subprocess.run([checker, str(spec_path)],
                          capture_output=True, text=True)
    try:
        out = json.loads(proc.stdout)
    except ValueError:
        out = {"_stdout": proc.stdout, "_stderr": proc.stderr}
    return proc.returncode, out


def checks_by_id(out):
    return {c["id"]: c for c in out.get("checks", [])}


def main():
    if not SIGIL:
        print("NG: sigil が見つからない（PATH か環境変数 SIGIL）")
        return 1
    with tempfile.TemporaryDirectory(prefix="sumitsubo-test5d-") as tmp:
        checker = build(HERE / "checker.sigil", tmp)
        judge = build(HERE / "judge.sigil", tmp)
        base = load_example("mounting_bracket_geometric.json")

        def case_dir(name):
            d = Path(tmp) / name
            d.mkdir()
            return d

        # (a) 正常系: 平面度・平行度・直角度・位置度がモデル上検査で合格。
        # 現物公差は optional/unverified で明示され、総合判定は落とさない。
        d = case_dir("a")
        code, out = run_driver(base, d, checker, judge)
        cs = checks_by_id(out)
        check("a: 終了0・stage1/2/3/5d/overall/conformance pass",
              code == 0 and all(out.get(k) == "pass" for k in
                                ("stage1", "stage2", "stage3", "stage5d",
                                 "overall", "conformance")),
              f"code={code} out={ {k: out.get(k) for k in ('stage1','stage2','stage3','stage5d','overall')} }")
        for tid in ("base_flatness", "base_top_parallelism",
                    "wall_perpendicularity", "hole_position"):
            c = cs.get(f"geometric_tolerance:{tid}", {})
            check(f"a: geometric_tolerance:{tid} pass（scope=stage5d）",
                  c.get("status") == "pass" and c.get("scope") == "stage5d"
                  and bool(c.get("reason")), str(c))
        phys = cs.get("geometric_tolerance_physical", {})
        check("a: 現物公差は optional/unverified で範囲外と明示",
              phys.get("status") == "unverified"
              and phys.get("scope") == "optional"
              and "製造後検査" in phys.get("reason", "")
              and "未検証" in phys.get("reason", ""), str(phys))
        check("a: 宣言の写し（datums/geometric_tolerances）が結果にある",
              out.get("datums") == base["datums"]
              and out.get("geometric_tolerances") == base["geometric_tolerances"],
              f"{out.get('datums')} {out.get('geometric_tolerances')}")
        named = {f["name"]: f for f in out.get("named_features") or []}
        check("a: 名前つき形状要素の測定（平面の法線・穴軸）がある",
              named.get("base.bottom", {}).get("kind") == "plane"
              and named.get("base.bottom", {}).get("normal") == [-0.0, -0.0, -1.0]
              and named.get("wall.outer", {}).get("normal") == [-0.0, 1.0, 0.0]
              and len(named.get("hole:mount_holes", {}).get("axes", [])) == 4,
              str(named))
        pos = cs.get("geometric_tolerance:hole_position", {})
        check("a: 位置度の公称関係（中心ずれ0）が測定に出る",
              (pos.get("measured") or {}).get("nominal_relation", {})
              .get("max_center_deviation_mm") == 0.0, str(pos))

        # (b) 未宣言: stage5d は unverified、総合判定は従来どおり。
        d = case_dir("b")
        code, out = run_driver(load_example("mounting_bracket.json"), d,
                               checker, judge)
        cs = checks_by_id(out)
        check("b: 未宣言は stage5d unverified・overall pass",
              code == 0 and out.get("stage5d") == "unverified"
              and out.get("overall") == "pass"
              and cs.get("geometric_tolerances", {}).get("status") == "unverified"
              and cs.get("geometric_tolerances", {}).get("scope") == "optional",
              f"code={code} stage5d={out.get('stage5d')} overall={out.get('overall')}")

        # (c) flat_panel でも名前つき形状要素で宣言できる。
        panel = load_example("cover_plate.json")
        panel["datums"] = [{"id": "A", "feature": "panel.bottom"},
                           {"id": "B", "feature": "panel.edge_x0"},
                           {"id": "C", "feature": "panel.edge_y0"}]
        panel["geometric_tolerances"] = [
            {"id": "panel_flatness", "kind": "flatness",
             "feature": "panel.bottom", "value_mm": 0.05},
            {"id": "panel_parallelism", "kind": "parallelism",
             "feature": "panel.top", "value_mm": 0.1, "datums": ["A"]},
            {"id": "edge_perpendicularity", "kind": "perpendicularity",
             "feature": "panel.edge_x1", "value_mm": 0.1, "datums": ["A"]},
            {"id": "screw_perpendicularity", "kind": "perpendicularity",
             "feature": "hole:screw_holes", "value_mm": 0.1, "datums": ["A"]},
            {"id": "screw_position", "kind": "position",
             "feature": "hole:screw_holes", "value_mm": 0.4,
             "zone": "diameter", "datums": ["A", "B", "C"]},
        ]
        d = case_dir("c")
        code, out = run_driver(panel, d, checker, judge)
        check("c: flat_panel の幾何公差が stage5d/overall pass",
              code == 0 and out.get("stage5d") == "pass"
              and out.get("overall") == "pass",
              f"code={code} stage5d={out.get('stage5d')} overall={out.get('overall')}")

        # (d) 段1で壊した宣言を理由付きで弾く（生成へ進まない）。
        def checker_broken(name, mutate, reason_part):
            spec = copy.deepcopy(base)
            mutate(spec)
            d = case_dir(f"d-{name}")
            code, out = run_checker(spec, d, checker)
            cs = checks_by_id(out)
            c = cs.get("geometric_tolerances", {})
            check(f"d-{name}: 終了1・geometric_tolerances fail（{reason_part}）",
                  code == 1 and out.get("stage1") == "fail"
                  and c.get("status") == "fail"
                  and reason_part in c.get("reason", ""),
                  f"code={code} {c}")

        checker_broken(
            "feature-kind",
            lambda s: s["geometric_tolerances"][0].update(
                feature="hole:mount_holes"),
            "付着先は平面")
        checker_broken(
            "unknown-feature",
            lambda s: s["geometric_tolerances"][0].update(feature="base.middle"),
            "名前つき形状要素に無い")
        checker_broken(
            "unknown-hole",
            lambda s: s["geometric_tolerances"][3].update(feature="hole:nope"),
            "名前つき形状要素に無い")
        checker_broken(
            "datum-undefined",
            lambda s: s["geometric_tolerances"][1].update(datums=["Z"]),
            "データムが未定義")
        checker_broken(
            "unknown-kind",
            lambda s: s["geometric_tolerances"][0].update(kind="roundness"),
            "未対応の種類")
        checker_broken(
            "value-zero",
            lambda s: s["geometric_tolerances"][0].update(value_mm=0),
            "value_mm は正")
        checker_broken(
            "value-negative",
            lambda s: s["geometric_tolerances"][0].update(value_mm=-0.1),
            "value_mm は正")
        checker_broken(
            "position-mismatch",
            lambda s: s["geometric_tolerances"][3].update(value_mm=0.2),
            "2倍と等価")
        checker_broken(
            "datum-kind",
            lambda s: (s["datums"].append(
                {"id": "D", "feature": "hole:mount_holes"}),
                s["geometric_tolerances"][1].update(datums=["D"])),
            "データムは平面")
        checker_broken(
            "flatness-datum",
            lambda s: s["geometric_tolerances"][0].update(datums=["A"]),
            "平面度）にはデータムを宣言できない")
        checker_broken(
            "zone-missing",
            lambda s: s["geometric_tolerances"][3].pop("zone"),
            "zone: diameter")
        checker_broken(
            "duplicate-id",
            lambda s: s["geometric_tolerances"][1].update(id="base_flatness"),
            "id が重複")
        checker_broken(
            "datum-unknown-feature",
            lambda s: s["datums"][0].update(feature="wall.middle"),
            "名前つき形状要素に無い")

        # (e) 公称幾何関係の矛盾は判定器で理由付き不合格になり総合も fail。
        def judge_broken(name, gen_spec, mutate, check_id, reason_part):
            spec = copy.deepcopy(gen_spec)
            mutate(spec)
            d = case_dir(f"e-{name}")
            judge_spec = d / "judge_spec.json"
            judge_spec.write_text(json.dumps(spec), encoding="utf-8")
            code, out = run_driver(gen_spec, d, checker, judge,
                                   extra=("--judge-spec", str(judge_spec)))
            cs = checks_by_id(out)
            c = cs.get(check_id, {})
            check(f"e-{name}: 終了1・{check_id} fail・overall fail",
                  code == 1 and out.get("stage5d") == "fail"
                  and out.get("overall") == "fail"
                  and c.get("status") == "fail"
                  and c.get("scope") == "stage5d"
                  and reason_part in c.get("reason", ""),
                  f"code={code} stage5d={out.get('stage5d')} {c}")

        # 平行度なのに公称で直角（wall.outer と base.bottom）
        judge_broken(
            "parallelism-contradiction", base,
            lambda s: s["geometric_tolerances"][1].update(feature="wall.outer"),
            "geometric_tolerance:base_top_parallelism", "公称で平行でない")
        # 直角度なのに公称で平行（wall.outer と wall.inner）
        def perp_parallel(s):
            s["datums"].append({"id": "D", "feature": "wall.inner"})
            s["geometric_tolerances"][2].update(datums=["D"])
        judge_broken(
            "perpendicularity-contradiction", base, perp_parallel,
            "geometric_tolerance:wall_perpendicularity", "公称で直角でない")
        # 同軸度なのに穴軸が離れている
        two_holes = copy.deepcopy(base)
        two_holes["holes"].append({
            "id": "pilot_holes",
            "centers_mm": [[20, 10], [60, 10], [20, 30], [60, 30]],
            "diameter_mm": {"nominal": 3.5, "tol_plus": 0.1, "tol_minus": 0.1},
            "position_tol_mm": 0.2, "edge_distance_min_mm": 6})
        def coaxial_apart(s):
            s["datums"].append({"id": "D", "feature": "hole:pilot_holes"})
            s["geometric_tolerances"].append({
                "id": "hole_coaxiality", "kind": "coaxiality",
                "feature": "hole:mount_holes", "value_mm": 0.1,
                "zone": "diameter", "datums": ["D"]})
        judge_broken(
            "coaxiality-contradiction", two_holes, coaxial_apart,
            "geometric_tolerance:hole_coaxiality", "公称で同軸でない")

        # (f) 既存STEP測定で穴中心が公差内（0.05mm）ずれていても、
        # worker の対応付けで落とさず位置度が合格する（測定／判定境界）。
        d = case_dir("f")
        code, out = run_driver(base, d, checker, judge)
        step_path = d / "out" / "mounting_bracket_geometric.step"
        shifted = copy.deepcopy(base)
        shifted["holes"][0]["centers_mm"] = [
            [x + 0.05, y] for x, y in base["holes"][0]["centers_mm"]]
        d2 = case_dir("f-measure")
        code, out = run_driver(shifted, d2, checker, judge,
                               extra=("--measure-step", str(step_path)))
        cs = checks_by_id(out)
        check("f: 公差内の中心ずれでも位置度が合格する",
              code == 0 and out.get("stage5d") == "pass"
              and cs.get("geometric_tolerance:hole_position", {})
              .get("status") == "pass",
              f"code={code} stage5d={out.get('stage5d')} "
              f"{cs.get('geometric_tolerance:hole_position')}")

        # (g) geometric_tolerances が配列でない判定仕様は stage5d fail。
        spec = copy.deepcopy(base)
        spec["geometric_tolerances"] = {"id": "x"}
        d = case_dir("g")
        judge_spec = d / "judge_spec.json"
        judge_spec.write_text(json.dumps(spec), encoding="utf-8")
        code, out = run_driver(base, d, checker, judge,
                               extra=("--judge-spec", str(judge_spec)))
        cs = checks_by_id(out)
        check("g: 配列でない geometric_tolerances は stage5d fail",
              code == 1 and out.get("stage5d") == "fail"
              and cs.get("geometric_tolerances", {}).get("status") == "fail"
              and cs.get("geometric_tolerances", {}).get("scope") == "stage5d",
              f"code={code} {cs.get('geometric_tolerances')}")

    if failures:
        print(f"NG: {len(failures)}件失敗: {failures}")
        return 1
    print("ok: test_stage5d 全件合格")
    return 0


if __name__ == "__main__":
    sys.exit(main())
