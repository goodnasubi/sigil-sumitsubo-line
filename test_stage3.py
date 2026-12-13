#!/usr/bin/env python3
"""Sumitsubo 段3テスト（干渉・製造条件検査とDXF書き出し）。

前提: sigil が PATH にあるか環境変数 SIGIL で指定できること。
build123d 入り Python は環境変数 SUMITSUBO_PYTHON、無ければ現在の Python。
CI では requirements-backend.txt で版固定して導入する。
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
    with tempfile.TemporaryDirectory(prefix="sumitsubo-test3-") as tmp:
        checker = build(HERE / "checker.sigil", tmp)
        judge = build(HERE / "judge.sigil", tmp)
        base = load_example("mounting_bracket.json")

        def case_dir(name):
            d = Path(tmp) / name
            d.mkdir()
            return d

        # (a) 正常系: 段3必須集合がすべて通り、overall/conformance も合格。
        d = case_dir("a")
        code, out = run_driver(base, d, checker, judge)
        cs = checks_by_id(out)
        check("a: 終了0", code == 0, f"code={code} out={out}")
        check("a: stage2/stage3/overall pass",
              out.get("stage2") == "pass" and out.get("stage3") == "pass"
              and out.get("overall") == "pass"
              and out.get("conformance") == "pass",
              str({k: out.get(k) for k in ("stage2", "stage3", "overall")}))
        for cid in ("bend_radius", "interference", "mfg_hole_diameter_min",
                    "mfg_flange_min", "mfg_wall_min", "manufacturing_rules",
                    "dxf_flat_pattern"):
            check(f"a: {cid} pass", cs.get(cid, {}).get("status") == "pass",
                  str(cs.get(cid)))
        check("a: 曲げ半径測定値 3.0",
              cs.get("bend_radius", {}).get("measured") == 3.0,
              str(cs.get("bend_radius")))
        check("a: keepout最小距離 7.0・交差0",
              cs.get("interference", {}).get("measured", {}).get("min_distance_mm") == 7.0
              and cs.get("interference", {}).get("measured", {}).get(
                  "intersection_volume_mm3") == 0.0,
              str(cs.get("interference")))
        check("a: DXFが宣言フォルダにある",
              (d / "out" / "mounting_bracket.dxf").is_file())
        outline = cs.get("dxf_flat_pattern", {}).get("measured", {}).get(
            "outline_size_mm") or []
        check("a: DXF展開輪郭 80 x 約65.069",
              len(outline) == 2 and outline[0] == 80.0
              and abs(outline[1] - 65.068583) < 0.001, str(outline))

        # (b) keepout箱が生成物と干渉する配置は fail。
        spec_b = copy.deepcopy(base)
        spec_b["clearance"]["keepout_box_mm"] = {
            "min_mm": [0, 0, 0], "max_mm": [80, 40, 30]}
        d = case_dir("b-overlap")
        code, out = run_driver(spec_b, d, checker, judge)
        cs = checks_by_id(out)
        check("b: 干渉で終了1・stage3 fail",
              code == 1 and out.get("stage3") == "fail",
              f"code={code} stage3={out.get('stage3')}")
        check("b: interference fail・交差体積が正",
              cs.get("interference", {}).get("status") == "fail"
              and cs.get("interference", {}).get("measured", {}).get(
                  "intersection_volume_mm3", 0) > 0,
              str(cs.get("interference")))

        # (c) すきま不足（最小距離0.5 < min_gap 1.0）は fail。
        spec_c = copy.deepcopy(base)
        spec_c["clearance"]["keepout_box_mm"] = {
            "min_mm": [0, 0, 10], "max_mm": [80, 36.5, 30]}
        d = case_dir("c-gap")
        code, out = run_driver(spec_c, d, checker, judge)
        cs = checks_by_id(out)
        check("c: すきま不足で stage3 fail",
              code == 1 and out.get("stage3") == "fail"
              and cs.get("interference", {}).get("status") == "fail",
              f"code={code} {cs.get('interference')}")

        # (d) 製造規則違反（判定仕様をずらす）: 最小穴径・最小フランジ・
        #     最小肉厚・曲げ半径の下限を実測より厳しくすると各項目が fail。
        spec_d = copy.deepcopy(base)
        spec_d["manufacturing"]["rules"].update({
            "bend_radius_min_mm": 5.0,
            "hole_diameter_min_mm": 5.0,
            "flange_min_mm": 50.0,
            "wall_min_mm": 5.0,
        })
        d = case_dir("d-rules")
        judge_spec = d / "judge_spec.json"
        judge_spec.write_text(json.dumps(spec_d), encoding="utf-8")
        code, out = run_driver(base, d, checker, judge,
                               extra=("--judge-spec", str(judge_spec)))
        cs = checks_by_id(out)
        check("d: 規則違反で終了1・stage3 fail",
              code == 1 and out.get("stage3") == "fail",
              f"code={code} stage3={out.get('stage3')}")
        for cid in ("bend_radius", "mfg_hole_diameter_min", "mfg_flange_min",
                    "mfg_wall_min", "manufacturing_rules"):
            check(f"d: {cid} fail", cs.get(cid, {}).get("status") == "fail",
                  str(cs.get(cid)))

        # (e) 曲げ半径を大きく宣言すると生成に追随する。
        spec_e = copy.deepcopy(base)
        spec_e["manufacturing"]["rules"]["bend_radius_min_mm"] = 4.0
        d = case_dir("e-bend4")
        code, out = run_driver(spec_e, d, checker, judge)
        cs = checks_by_id(out)
        check("e: R4で stage3 pass",
              code == 0 and out.get("stage3") == "pass",
              f"code={code} stage3={out.get('stage3')}")
        check("e: 曲げ半径測定値が 4.0 に追随",
              cs.get("bend_radius", {}).get("measured") == 4.0,
              str(cs.get("bend_radius")))

        # (f) dxf 宣言済みでも今回書き出さなければ dxf 検査は未検証。
        d = case_dir("f-no-dxf")
        code, out = run_driver(base, d, checker, judge,
                               extra=("--format", "step", "--format", "stl"))
        cs = checks_by_id(out)
        check("f: DXF未書き出しで stage3 unverified・終了0",
              code == 0 and out.get("stage3") == "unverified"
              and cs.get("dxf_flat_pattern", {}).get("status") == "unverified",
              f"code={code} stage3={out.get('stage3')}")
        check("f: DXFファイルが作られない",
              not (d / "out" / "mounting_bracket.dxf").exists())

        # (g) 規則・clearance・dxf 未宣言の仕様は段3未検証（合格と偽らない）。
        d = case_dir("g-optional")
        code, out = run_driver(load_example("optional_missing.json"),
                               d, checker, judge)
        cs = checks_by_id(out)
        check("g: 未宣言では stage3 unverified",
              code == 0 and out.get("stage3") == "unverified",
              f"code={code} stage3={out.get('stage3')}")
        for cid in ("bend_radius", "interference", "manufacturing_rules",
                    "dxf_flat_pattern"):
            check(f"g: {cid} unverified",
                  cs.get(cid, {}).get("status") == "unverified",
                  str(cs.get(cid)))

        # (h) dxf 未宣言の仕様へ dxf を要求すると弾かれ、ファイルが作られない。
        spec_h = copy.deepcopy(base)
        spec_h["effects"]["writes"] = [
            w for w in spec_h["effects"]["writes"] if w["format"] != "dxf"]
        d = case_dir("h-undeclared-dxf")
        code, out = run_driver(spec_h, d, checker, judge,
                               extra=("--format", "dxf"))
        check("h: 宣言外 dxf を弾く",
              code == 1 and out.get("stage3") == "fail"
              and not (d / "out").exists(), f"code={code}")

        # (i) keepout箱の宣言が矛盾（min>=max）なら段1で弾かれ生成しない。
        d = case_dir("i-invalid-box")
        code, out = run_driver(load_example("invalid_keepout_box.json"),
                               d, checker, judge)
        check("i: 不正なkeepout箱で stage1 fail・出力なし",
              code == 1 and out.get("stage1") == "fail"
              and not (d / "out").exists(),
              f"code={code} stage1={out.get('stage1')}")

        # (j) 関係制約だけの曲げ宣言でも板厚分のRで生成し合格する。
        spec_j = copy.deepcopy(base)
        del spec_j["manufacturing"]["rules"]["bend_radius_min_mm"]
        d = case_dir("j-bend-vs-only")
        code, out = run_driver(spec_j, d, checker, judge)
        cs = checks_by_id(out)
        check("j: 関係制約のみで stage3 pass・R=板厚",
              code == 0 and out.get("stage3") == "pass"
              and cs.get("bend_radius", {}).get("measured") == 3.0
              and cs.get("dxf_flat_pattern", {}).get("status") == "pass",
              f"code={code} stage3={out.get('stage3')} {cs.get('bend_radius')}")

        # (k) 位置公差が重なる近接穴でもDXFの円を1対1で対応付ける。
        spec_k = copy.deepcopy(base)
        spec_k["holes"] = [{
            "id": "close_holes",
            "centers_mm": [[20, 15], [25, 15]],
            "diameter_mm": {"nominal": 4.5, "tol_plus": 0.1, "tol_minus": 0.1},
            "position_tol_mm": 6, "edge_distance_min_mm": 6,
        }]
        d = case_dir("k-close-holes")
        code, out = run_driver(spec_k, d, checker, judge)
        cs = checks_by_id(out)
        check("k: 近接穴でも dxf_flat_pattern pass",
              code == 0
              and cs.get("dxf_flat_pattern", {}).get("status") == "pass",
              f"code={code} {cs.get('dxf_flat_pattern')}")

        # (l) 判定仕様だけkeepout箱を変えても、元の測定値で合格しない。
        spec_l = copy.deepcopy(base)
        spec_l["clearance"]["keepout_box_mm"] = {
            "min_mm": [0, 0, 0], "max_mm": [80, 40, 30]}
        d = case_dir("l-judge-box-mismatch")
        judge_spec = d / "judge_spec.json"
        judge_spec.write_text(json.dumps(spec_l), encoding="utf-8")
        code, out = run_driver(base, d, checker, judge,
                               extra=("--judge-spec", str(judge_spec)))
        cs = checks_by_id(out)
        check("l: 判定仕様の箱不一致で interference fail",
              code == 1 and out.get("stage3") == "fail"
              and cs.get("interference", {}).get("status") == "fail",
              f"code={code} {cs.get('interference')}")

    if failures:
        print(f"失敗: {len(failures)} 件 {failures}")
        return 1
    print("段3テスト全合格")
    return 0


if __name__ == "__main__":
    sys.exit(main())
