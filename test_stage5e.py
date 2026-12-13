#!/usr/bin/env python3
"""Sumitsubo 段5小段5eテスト（AP242意味的PMI）。

前提は test_stage5a.py と同じ（SIGIL / SUMITSUBO_PYTHON）。
pmi 宣言仕様だけが AP242 で書き出され、寸法公差・幾何公差・データム・
材料・検証特性・許容差符号が項目ごとに読み戻し照合されること、書けない
注記・図形PMIの要求が未検証になること、値をずらした改変STEPが
不合格になることを確かめる（ADR 0006 決定7・8、未決定事項3の決定）。
"""
import copy
import json
import os
import re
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


def step_text(cwd, spec):
    return (Path(cwd) / "out" / f"{spec['name']}.step").read_text(
        encoding="utf-8", errors="replace")


def tolerance_values_from_text(text):
    """STEPテキストから TOLERANCE_VALUE の (lower, upper) を別経路で読む。"""
    measures = {}
    for m in re.finditer(
            r"#(\d+)\s*=\s*MEASURE_WITH_UNIT\(\s*(-?[0-9]+(?:\.[0-9]*)?"
            r"(?:E[+-]?[0-9]+)?)\s*,", text):
        measures[m.group(1)] = float(m.group(2))
    values = []
    for m in re.finditer(r"TOLERANCE_VALUE\(#(\d+),#(\d+)\)", text):
        values.append((measures[m.group(1)], measures[m.group(2)]))
    return sorted(values)


def expected_tolerance_values(spec):
    values = []
    for d in spec["dimensions"]:
        values.append((-d["tol_minus_mm"], d["tol_plus_mm"]))
    t = spec["material"]["thickness_mm"]
    values.append((-t["tol_minus"], t["tol_plus"]))
    for g in spec.get("holes") or []:
        dia = g["diameter_mm"]
        for _ in g["centers_mm"]:
            values.append((-dia["tol_minus"], dia["tol_plus"]))
    return sorted(values)


def main():
    if not SIGIL:
        print("NG: sigil が見つからない（PATH か環境変数 SIGIL）")
        return 1
    with tempfile.TemporaryDirectory(prefix="sumitsubo-test5e-") as tmp:
        checker = build(HERE / "checker.sigil", tmp)
        judge = build(HERE / "judge.sigil", tmp)
        base = load_example("mounting_bracket_pmi.json")

        def case_dir(name):
            d = Path(tmp) / name
            d.mkdir()
            return d

        # (a) 正常系: 項目ごとの往復がすべて合格し、STEPはAP242。
        d = case_dir("a")
        code, out = run_driver(base, d, checker, judge)
        cs = checks_by_id(out)
        check("a: 終了0・stage1/2/3/5d/5e/overall/conformance pass",
              code == 0 and all(out.get(k) == "pass" for k in
                                ("stage1", "stage2", "stage3", "stage5d",
                                 "stage5e", "overall", "conformance")),
              f"code={code} out={ {k: out.get(k) for k in ('stage1','stage2','stage3','stage5d','stage5e','overall')} }")
        for cid in ("pmi_schema",
                    "pmi_dimension:flange_length",
                    "pmi_dimension:flange_width",
                    "pmi_dimension:height",
                    "pmi_dimension:thickness",
                    "pmi_hole_diameter:mount_holes",
                    "pmi_datum:A", "pmi_datum:B", "pmi_datum:C",
                    "pmi_geometric_tolerance:base_flatness",
                    "pmi_geometric_tolerance:base_top_parallelism",
                    "pmi_geometric_tolerance:wall_perpendicularity",
                    "pmi_geometric_tolerance:hole_position",
                    "pmi_item_counts", "pmi_material",
                    "pmi_validation_properties", "pmi_tolerance_sign"):
            c = cs.get(cid, {})
            check(f"a: {cid} pass（scope=stage5e）",
                  c.get("status") == "pass" and c.get("scope") == "stage5e"
                  and bool(c.get("reason")), str(c))
        for cid, part in (("pmi_graphical", "図形PMI"),
                          ("pmi_other_readers", "他の読み手")):
            c = cs.get(cid, {})
            check(f"a: {cid} は optional/unverified で明示",
                  c.get("status") == "unverified"
                  and c.get("scope") == "optional"
                  and part in c.get("reason", "")
                  and "未検証" in c.get("reason", "") or cid == "pmi_graphical"
                  and c.get("status") == "unverified"
                  and c.get("scope") == "optional"
                  and "書いていない" in c.get("reason", ""), str(c))
        text = step_text(d, base)
        check("a: STEPのFILE_SCHEMAがAP242",
              "AP242_MANAGED_MODEL_BASED_3D_ENGINEERING" in text, text[:400])
        got_signs = tolerance_values_from_text(text)
        want_signs = expected_tolerance_values(base)
        check("a: TOLERANCE_VALUE lower_bound=-tol_minus（テキスト別経路）",
              got_signs == want_signs
              and all(lower <= 0 for lower, _ in got_signs),
              f"got={got_signs} want={want_signs}")
        pr = out.get("pmi_readback") or {}
        check("a: 読み戻し項目数（寸法8・幾何公差7・データム3・材料1）",
              out.get("pmi") == {}
              and len(pr.get("dimensions") or []) == 8
              and len(pr.get("geometric_tolerances") or []) == 7
              and len(pr.get("datums") or []) == 3
              and len(pr.get("materials") or []) == 1
              and (pr.get("validation_properties") or {}).get("volume_mm3", 0) > 0
              and pr.get("notes_count") == 0
              and pr.get("graphical_counts") == {
                  "DRAUGHTING_MODEL": 0,
                  "TESSELLATED_ANNOTATION_OCCURRENCE": 0},
              str({k: pr.get(k) for k in
                   ("file_schema", "notes_count", "graphical_counts")}))
        base_step = d / "out" / "mounting_bracket_pmi.step"

        # (b) pmi未宣言: AP214のまま、stage5eは未検証でも総合は落とさない。
        spec = load_example("mounting_bracket_geometric.json")
        d = case_dir("b")
        code, out = run_driver(spec, d, checker, judge)
        cs = checks_by_id(out)
        text = step_text(d, spec)
        check("b: 未宣言は stage5e unverified・overall pass・STEPはAP214",
              code == 0 and out.get("stage5e") == "unverified"
              and out.get("stage5d") == "pass"
              and out.get("overall") == "pass"
              and cs.get("pmi", {}).get("status") == "unverified"
              and cs.get("pmi", {}).get("scope") == "optional"
              and "10303 214" in text and "AP242_MANAGED" not in text,
              f"code={code} stage5e={out.get('stage5e')} overall={out.get('overall')}")

        # (c) flat_panel でも寸法・穴径・データム・幾何公差が往復する。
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
        panel["pmi"] = {}
        d = case_dir("c")
        code, out = run_driver(panel, d, checker, judge)
        cs = checks_by_id(out)
        check("c: flat_panel のPMI往復が stage5e/overall pass",
              code == 0 and out.get("stage5e") == "pass"
              and out.get("overall") == "pass"
              and cs.get("pmi_dimension:length", {}).get("status") == "pass"
              and cs.get("pmi_dimension:width", {}).get("status") == "pass"
              and cs.get("pmi_dimension:thickness", {}).get("status") == "pass"
              and cs.get("pmi_hole_diameter:screw_holes", {}).get("status") == "pass"
              and cs.get("pmi_geometric_tolerance:screw_position", {})
              .get("status") == "pass",
              f"code={code} stage5e={out.get('stage5e')} overall={out.get('overall')}")

        # (d) 材料カタログ参照では解決密度がPMI材料に書かれる。
        spec = load_example("mounting_bracket_catalog.json")
        spec["pmi"] = {}
        d = case_dir("d")
        code, out = run_driver(spec, d, checker, judge)
        cs = checks_by_id(out)
        check("d: カタログ密度で pmi_material pass・stage5e/overall pass",
              code == 0 and out.get("stage5e") == "pass"
              and out.get("overall") == "pass"
              and cs.get("pmi_material", {}).get("status") == "pass",
              f"code={code} stage5e={out.get('stage5e')} {cs.get('pmi_material')}")

        # (e) 同軸度（穴データム）もPMIに書かれ読み戻せる。
        # 現在の板金部品型では公称で同軸な別穴グループを作れないため
        # （同心の別径穴は大きい穴に吸収される）、軸が離れた宣言で
        # PMI往復だけを確かめる。段5dの公称関係は不合格になるのが正しい。
        spec = copy.deepcopy(base)
        spec["holes"].append({
            "id": "pilot_holes",
            "centers_mm": [[20, 10], [60, 10], [20, 30], [60, 30]],
            "diameter_mm": {"nominal": 3.5, "tol_plus": 0.1, "tol_minus": 0.1},
            "position_tol_mm": 0.2, "edge_distance_min_mm": 6})
        spec["datums"].append({"id": "D", "feature": "hole:pilot_holes"})
        spec["geometric_tolerances"].append({
            "id": "hole_coaxiality", "kind": "coaxiality",
            "feature": "hole:mount_holes", "value_mm": 30.0,
            "zone": "diameter", "datums": ["D"]})
        d = case_dir("e")
        code, out = run_driver(spec, d, checker, judge)
        cs = checks_by_id(out)
        check("e: 同軸度と穴データムのPMI往復が pass（段5d公称関係は fail）",
              code == 1 and out.get("stage5e") == "pass"
              and out.get("stage5d") == "fail"
              and out.get("overall") == "fail"
              and cs.get("pmi_datum:D", {}).get("status") == "pass"
              and cs.get("pmi_geometric_tolerance:hole_coaxiality", {})
              .get("status") == "pass",
              f"code={code} stage5e={out.get('stage5e')} overall={out.get('overall')} "
              f"{cs.get('pmi_geometric_tolerance:hole_coaxiality')}")

        # (f) 注記・図形PMIの要求は書けないため未検証（合格と偽らない）。
        spec = copy.deepcopy(base)
        spec["pmi"] = {"notes": ["deburr all edges"], "graphical": True}
        d = case_dir("f")
        code, out = run_driver(spec, d, checker, judge)
        cs = checks_by_id(out)
        text = step_text(d, spec)
        check("f: 注記・図形PMI要求で stage5e/overall unverified・終了0",
              code == 0 and out.get("stage5e") == "unverified"
              and out.get("overall") == "unverified"
              and cs.get("pmi_notes", {}).get("status") == "unverified"
              and cs.get("pmi_notes", {}).get("scope") == "stage5e"
              and cs.get("pmi_graphical", {}).get("status") == "unverified"
              and cs.get("pmi_graphical", {}).get("scope") == "stage5e"
              and "deburr all edges" not in text,
              f"code={code} stage5e={out.get('stage5e')} overall={out.get('overall')}")

        # (g) 密度未宣言では材料を0で代用せず未検証にする。
        spec = copy.deepcopy(base)
        del spec["material"]["density_g_cm3"]
        del spec["mass_max_g"]
        d = case_dir("g")
        code, out = run_driver(spec, d, checker, judge)
        cs = checks_by_id(out)
        check("g: 密度未宣言で pmi_material unverified（scope=stage5e）",
              code == 0 and out.get("stage5e") == "unverified"
              and out.get("overall") == "unverified"
              and cs.get("pmi_material", {}).get("status") == "unverified"
              and cs.get("pmi_material", {}).get("scope") == "stage5e",
              f"code={code} stage5e={out.get('stage5e')} {cs.get('pmi_material')}")

        # (h) 段1で壊した pmi 宣言を理由付きで弾く。
        def checker_broken(name, spec, reason_part):
            d = case_dir(f"h-{name}")
            code, out = run_checker(spec, d, checker)
            cs = checks_by_id(out)
            c = cs.get("pmi", {})
            check(f"h-{name}: 終了1・pmi fail（{reason_part}）",
                  code == 1 and out.get("stage1") == "fail"
                  and c.get("status") == "fail"
                  and reason_part in c.get("reason", ""),
                  f"code={code} {c}")

        checker_broken("unknown-key",
                       load_example("invalid_pmi_unknown_key.json"), "未知")
        checker_broken("no-step",
                       load_example("invalid_pmi_no_step.json"), "step")
        spec = copy.deepcopy(base)
        spec["pmi"] = {"notes": "deburr"}
        checker_broken("notes-type", spec, "notes")
        spec = copy.deepcopy(base)
        spec["pmi"] = {"graphical": "yes"}
        checker_broken("graphical-type", spec, "graphical")
        spec = copy.deepcopy(base)
        spec["pmi"] = True
        checker_broken("not-object", spec, "オブジェクト")

        # (i) 判定仕様をずらすと該当PMI項目が不合格になる。
        spec = copy.deepcopy(base)
        spec["geometric_tolerances"][0]["value_mm"] = 0.15
        d = case_dir("i")
        judge_spec = d / "judge_spec.json"
        judge_spec.write_text(json.dumps(spec), encoding="utf-8")
        code, out = run_driver(base, d, checker, judge,
                               extra=("--judge-spec", str(judge_spec)))
        cs = checks_by_id(out)
        check("i: 幾何公差値をずらした判定仕様で stage5e/overall fail",
              code == 1 and out.get("stage5e") == "fail"
              and out.get("overall") == "fail"
              and cs.get("pmi_geometric_tolerance:base_flatness", {})
              .get("status") == "fail",
              f"code={code} stage5e={out.get('stage5e')}")

        # (j) 付着面対応の無い寸法idは書けず未検証になる。
        spec = copy.deepcopy(base)
        spec["dimensions"].append({
            "id": "extra_length", "nominal_mm": 10,
            "tol_plus_mm": 0.1, "tol_minus_mm": 0.1})
        d = case_dir("j")
        judge_spec = d / "judge_spec.json"
        judge_spec.write_text(json.dumps(spec), encoding="utf-8")
        code, out = run_driver(base, d, checker, judge,
                               extra=("--judge-spec", str(judge_spec)))
        cs = checks_by_id(out)
        check("j: 対応の無い寸法idは pmi_dimension 未検証・overall unverified",
              code == 0 and out.get("stage5e") == "unverified"
              and out.get("overall") == "unverified"
              and cs.get("pmi_dimension:extra_length", {}).get("status")
              == "unverified"
              and cs.get("pmi_dimension:extra_length", {}).get("scope")
              == "stage5e",
              f"code={code} stage5e={out.get('stage5e')} "
              f"{cs.get('pmi_dimension:extra_length')}")

        # (k) 改変STEP: PMIの値をテキストでずらすと不合格になる。
        original = base_step.read_text(encoding="utf-8", errors="replace")

        def tampered(name, old, new, check_id):
            assert old in original, f"tamper target not found: {old}"
            d = case_dir(f"k-{name}")
            step_path = d / "tampered.step"
            step_path.write_text(original.replace(old, new, 1),
                                 encoding="utf-8")
            code, out = run_driver(base, d, checker, judge,
                                   extra=("--measure-step", str(step_path)))
            cs = checks_by_id(out)
            check(f"k-{name}: 改変STEPで {check_id} fail・overall fail",
                  code == 1 and out.get("stage5e") == "fail"
                  and out.get("overall") == "fail"
                  and cs.get(check_id, {}).get("status") == "fail"
                  and cs.get(check_id, {}).get("scope") == "stage5e",
                  f"code={code} stage5e={out.get('stage5e')} {cs.get(check_id)}")

        tampered("geometric-value", "LENGTH_MEASURE(5.E-02)",
                 "LENGTH_MEASURE(1.5E-01)",
                 "pmi_geometric_tolerance:base_flatness")
        tampered("dimension-value", "POSITIVE_LENGTH_MEASURE(80.)",
                 "POSITIVE_LENGTH_MEASURE(81.)",
                 "pmi_dimension:flange_length")
        # 符号反転はOCCT読み戻しでは見分けられないため、テキスト照合で落とす。
        tampered("tolerance-sign", "MEASURE_WITH_UNIT(-0.5,",
                 "MEASURE_WITH_UNIT(0.5,", "pmi_tolerance_sign")

    if failures:
        print(f"NG: {len(failures)}件失敗: {failures}")
        return 1
    print("ok: test_stage5e 全件合格")
    return 0


if __name__ == "__main__":
    sys.exit(main())
