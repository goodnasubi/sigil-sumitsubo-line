#!/usr/bin/env python3
"""Sumitsubo 段5小段5aテスト（part_type判別子と flat_panel）。

前提は test_stage2.py と同じ（SIGIL / SUMITSUBO_PYTHON）。
正常仕様での合格と、宣言を1つずつ壊した仕様での理由付き不合格を確かめる。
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


def checks_by_id(out):
    return {c["id"]: c for c in out.get("checks", [])}


def main():
    if not SIGIL:
        print("NG: sigil が見つからない（PATH か環境変数 SIGIL）")
        return 1
    with tempfile.TemporaryDirectory(prefix="sumitsubo-test5a-") as tmp:
        checker = build(HERE / "checker.sigil", tmp)
        judge = build(HERE / "judge.sigil", tmp)
        base = load_example("cover_plate.json")

        def case_dir(name):
            d = Path(tmp) / name
            d.mkdir()
            return d

        # (a) flat_panel 正常系: 生成・STEP/STL/DXF・読み戻し・判定が合格。
        d = case_dir("a")
        code, out = run_driver(base, d, checker, judge)
        cs = checks_by_id(out)
        check("a: 終了0・stage1/2/3/overall/conformance pass",
              code == 0 and out.get("part_type") == "flat_panel"
              and all(out.get(k) == "pass" for k in
                      ("stage1", "stage2", "stage3", "overall", "conformance")),
              f"code={code} out={ {k: out.get(k) for k in ('part_type','stage1','stage2','stage3','overall')} }")
        check("a: STEP/STL/DXF が宣言フォルダにある",
              all((d / "out" / f"cover_plate.{fmt}").is_file()
                  for fmt in ("step", "stl", "dxf")))
        for cid in ("part_type", "roundtrip", "outer_dimensions", "envelope",
                    "thickness", "hole_position", "hole_diameter",
                    "hole_edge_distance", "interference",
                    "mfg_hole_diameter_min", "mfg_wall_min",
                    "manufacturing_rules", "dxf_flat_pattern"):
            check(f"a: {cid} pass", cs.get(cid, {}).get("status") == "pass",
                  str(cs.get(cid)))
        check("a: 板厚測定値が 2.0、端距離測定値が 10.0",
              cs.get("thickness", {}).get("measured") == 2.0
              and cs.get("hole_edge_distance", {}).get("measured") == 10.0,
              f"{cs.get('thickness')} {cs.get('hole_edge_distance')}")
        dxf = cs.get("dxf_flat_pattern", {}).get("measured") or {}
        check("a: DXF輪郭は 120x80・曲げ線なし・穴4件",
              dxf.get("outline_size_mm") == [120.0, 80.0]
              and dxf.get("bend_lines_mm") == []
              and len(dxf.get("circles", [])) == 4, str(dxf))

        # (b) 判定仕様を1つずつ壊すと、対応する検査が理由付きで不合格。
        def judge_broken(name, mutate, check_id):
            spec = copy.deepcopy(base)
            mutate(spec)
            d = case_dir(f"b-{name}")
            judge_spec = d / "judge_spec.json"
            judge_spec.write_text(json.dumps(spec), encoding="utf-8")
            code, out = run_driver(base, d, checker, judge,
                                   extra=("--judge-spec", str(judge_spec)))
            cs = checks_by_id(out)
            check(f"b-{name}: 終了1・{check_id} fail（理由付き）",
                  code == 1 and cs.get(check_id, {}).get("status") == "fail"
                  and bool(cs.get(check_id, {}).get("reason")),
                  f"code={code} {cs.get(check_id)}")

        def set_dim(spec, dim_id, nominal):
            for dim in spec["dimensions"]:
                if dim["id"] == dim_id:
                    dim["nominal_mm"] = nominal

        judge_broken("outer", lambda s: set_dim(s, "length", 100),
                     "outer_dimensions")
        judge_broken("hole-diameter",
                     lambda s: s["holes"][0]["diameter_mm"].update(nominal=5.0),
                     "hole_diameter")
        judge_broken("hole-position",
                     lambda s: s["holes"][0].update(
                         centers_mm=[[20, 10], [110, 10], [10, 70], [110, 70]]),
                     "hole_position")
        judge_broken("thickness",
                     lambda s: s["material"]["thickness_mm"].update(nominal=3.0),
                     "thickness")
        judge_broken("edge-distance",
                     lambda s: s["holes"][0].update(edge_distance_min_mm=15),
                     "hole_edge_distance")
        judge_broken("dxf", lambda s: set_dim(s, "width", 70),
                     "dxf_flat_pattern")
        judge_broken("part-type", lambda s: s.update(part_type="unknown_part"),
                     "part_type")

        # (c) 段1: part_type 未指定・未知型・工法不一致・必須id欠落・
        #     flat_panel への曲げ規則は生成へ進まず理由付き不合格。
        for fname in ("invalid_part_type_missing.json",
                      "invalid_part_type_unknown.json",
                      "invalid_part_type_process.json",
                      "invalid_flat_panel_missing_width.json",
                      "invalid_flat_panel_bend_rule.json"):
            d = case_dir(f"c-{fname}")
            code, out = run_driver(load_example(fname), d, checker, judge)
            cs = checks_by_id(out)
            check(f"c: {fname} は stage1/part_type fail・出力なし",
                  code == 1 and out.get("stage1") == "fail"
                  and cs.get("part_type", {}).get("status") == "fail"
                  and bool(cs.get("part_type", {}).get("reason"))
                  and not (d / "out").exists(),
                  f"code={code} {cs.get('part_type')}")

        # (d) 既存 L字ブラケット（part_type 明記後）が変わらず合格する。
        d = case_dir("d-l-bracket")
        code, out = run_driver(load_example("mounting_bracket.json"),
                               d, checker, judge)
        check("d: l_bracket 正常系が overall pass",
              code == 0 and out.get("part_type") == "l_bracket"
              and out.get("overall") == "pass",
              f"code={code} overall={out.get('overall')}")

        # (e) DXF 未宣言の flat_panel は DXF を書かず、未検証と明示する。
        spec_e = copy.deepcopy(base)
        spec_e["effects"]["writes"] = [
            w for w in spec_e["effects"]["writes"] if w["format"] != "dxf"]
        d = case_dir("e-no-dxf")
        code, out = run_driver(spec_e, d, checker, judge)
        cs = checks_by_id(out)
        check("e: DXF未宣言では dxf_flat_pattern unverified・ファイルなし",
              code == 0
              and cs.get("dxf_flat_pattern", {}).get("status") == "unverified"
              and not (d / "out" / "cover_plate.dxf").exists(),
              f"code={code} {cs.get('dxf_flat_pattern')}")

        # (f) 効果境界: network / machine_send / 宣言外形式では生成しない。
        for name, mutate, extra in (
                ("network", lambda s: s["effects"].update(network="allowed"), ()),
                ("machine_send",
                 lambda s: s["effects"].update(machine_send=True), ()),
                ("pdf", lambda s: None, ("--format", "pdf"))):
            spec_f = copy.deepcopy(base)
            mutate(spec_f)
            d = case_dir(f"f-{name}")
            code, out = run_driver(spec_f, d, checker, judge, extra=extra)
            check(f"f: {name} では生成へ進まない",
                  code == 1 and not (d / "out").exists(), f"code={code}")

        # (g) 端距離不足の生成仕様は段1で弾かれる。
        spec_g = copy.deepcopy(base)
        spec_g["holes"][0]["centers_mm"] = [[5, 10], [110, 10], [10, 70], [110, 70]]
        d = case_dir("g-edge")
        code, out = run_driver(spec_g, d, checker, judge)
        cs = checks_by_id(out)
        check("g: 端距離不足は stage1/holes fail・出力なし",
              code == 1 and out.get("stage1") == "fail"
              and cs.get("holes", {}).get("status") == "fail"
              and not (d / "out").exists(),
              f"code={code} {cs.get('holes')}")

    if failures:
        print(f"失敗: {len(failures)} 件 {failures}")
        return 1
    print("段5aテスト全合格")
    return 0


if __name__ == "__main__":
    sys.exit(main())
