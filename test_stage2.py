#!/usr/bin/env python3
"""Sumitsubo 段2テスト（生成と読み戻し照合）。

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
    with tempfile.TemporaryDirectory(prefix="sumitsubo-test-") as tmp:
        checker = build(HERE / "checker.sigil", tmp)
        judge = build(HERE / "judge.sigil", tmp)
        base = load_example("mounting_bracket.json")

        def case_dir(name):
            d = Path(tmp) / name
            d.mkdir()
            return d

        # (a) 正常系: STEP/STL が宣言フォルダへ、読み戻しが公差内、stage2 pass。
        #     段3必須集合も宣言済みのため overall/conformance も pass。
        d = case_dir("a")
        code, out = run_driver(base, d, checker, judge)
        cs = checks_by_id(out)
        check("a: 終了0", code == 0, f"code={code} out={out}")
        check("a: stage2 pass", out.get("stage2") == "pass", str(out.get("stage2")))
        check("a: overall/conformance pass",
              out.get("overall") == "pass" and out.get("conformance") == "pass")
        check("a: STEP/STL が宣言フォルダにある",
              (d / "out" / "mounting_bracket.step").is_file()
              and (d / "out" / "mounting_bracket.stl").is_file())
        for cid in ("roundtrip", "outer_dimensions", "envelope", "thickness",
                    "hole_position", "hole_diameter", "volume", "mass"):
            check(f"a: {cid} pass", cs.get(cid, {}).get("status") == "pass",
                  str(cs.get(cid)))
        check("a: 曲げ半径は pass（段3）",
              cs.get("bend_radius", {}).get("status") == "pass")
        check("a: 干渉は pass（段3）",
              cs.get("interference", {}).get("status") == "pass")

        # (b) パラメータ変更（穴位置・板厚）で再生成し、新しい宣言に追随する。
        spec_b = copy.deepcopy(base)
        spec_b["material"]["thickness_mm"]["nominal"] = 4.0
        spec_b["holes"][0]["centers_mm"] = [[12, 12], [68, 12], [12, 28], [68, 28]]
        # 板厚を増やすと体積・質量も増えるため、上限宣言も合わせて変える。
        spec_b["manufacturing"]["rules"]["bend_radius_min_mm"] = 4.0
        spec_b["volume_max_cm3"] = 30
        spec_b["mass_max_g"] = 80
        d = case_dir("b")
        code, out = run_driver(spec_b, d, checker, judge)
        cs = checks_by_id(out)
        check("b: stage2 pass", code == 0 and out.get("stage2") == "pass",
              f"code={code} stage2={out.get('stage2')}")
        check("b: 板厚測定値が 4.0 に追随",
              cs.get("thickness", {}).get("measured") == 4.0,
              str(cs.get("thickness")))
        centers = sorted(tuple(h["center_mm"])
                         for h in cs.get("hole_position", {}).get("measured") or [])
        check("b: 穴中心測定値が新しい宣言に追随",
              centers == [(12.0, 12.0), (12.0, 28.0), (68.0, 12.0), (68.0, 28.0)],
              str(centers))

        # (c) 宣言を実物とずらす（生成仕様と判定仕様をずらす）と fail。
        spec_c = copy.deepcopy(base)
        for dim in spec_c["dimensions"]:
            if dim["id"] == "flange_length":
                dim["nominal_mm"] = 70
        d = case_dir("c")
        judge_spec = d / "judge_spec.json"
        judge_spec.write_text(json.dumps(spec_c), encoding="utf-8")
        code, out = run_driver(base, d, checker, judge,
                               extra=("--judge-spec", str(judge_spec)))
        cs = checks_by_id(out)
        check("c: 終了1・stage2 fail",
              code == 1 and out.get("stage2") == "fail",
              f"code={code} stage2={out.get('stage2')}")
        check("c: outer_dimensions fail",
              cs.get("outer_dimensions", {}).get("status") == "fail")

        # (d) 壊れた STEP の読み戻し失敗が検出され fail。
        d = case_dir("d")
        broken = d / "broken.step"
        broken.write_text("not a step file\n", encoding="utf-8")
        code, out = run_driver(base, d, checker, judge,
                               extra=("--measure-step", str(broken)))
        cs = checks_by_id(out)
        check("d: 終了1・stage2 fail",
              code == 1 and out.get("stage2") == "fail",
              f"code={code} stage2={out.get('stage2')}")
        check("d: roundtrip fail",
              cs.get("roundtrip", {}).get("status") == "fail")

        # (e) 宣言外形式・宣言フォルダ外要求は弾かれ、ファイルが作られない。
        d = case_dir("e1")
        code, out = run_driver(base, d, checker, judge, extra=("--format", "pdf"))
        check("e: 宣言外形式 pdf を弾く", code == 1 and out.get("stage2") == "fail")
        check("e: pdf 要求でファイルが作られない", not (d / "out").exists())
        d = case_dir("e2")
        code, out = run_driver(base, d, checker, judge,
                               extra=("--out-dir", "elsewhere/"))
        check("e: 宣言フォルダ外要求を弾く", code == 1 and out.get("stage2") == "fail")
        check("e: フォルダ外要求でファイルが作られない",
              not (d / "elsewhere").exists() and not (d / "out").exists())

        # network / machine_send は生成へ進まない。
        for name, mutate in (
                ("network", lambda s: s["effects"].update(network="allowed")),
                ("machine_send", lambda s: s["effects"].update(machine_send=True))):
            spec_x = copy.deepcopy(base)
            mutate(spec_x)
            d = case_dir(f"e-{name}")
            code, out = run_driver(spec_x, d, checker, judge)
            check(f"e: {name} では生成へ進まない",
                  code == 1 and not (d / "out").exists(),
                  f"code={code}")

        # 対応外仕様（原点が中心）は理由付きで弾かれる。
        d = case_dir("unsupported")
        code, out = run_driver(load_example("center_origin_bracket.json"),
                               d, checker, judge)
        cs = checks_by_id(out)
        check("対応外: 原点中心を弾く",
              code == 1 and cs.get("supported_shape", {}).get("status") == "fail"
              and not (d / "out").exists(), f"code={code} out={out}")

        # 高さが板厚の2倍未満でも板厚を誤認しない（壁の残り高さと区別する）。
        spec_g = copy.deepcopy(base)
        for dim in spec_g["dimensions"]:
            if dim["id"] == "height":
                dim["nominal_mm"] = 5
        d = case_dir("g-low-height")
        code, out = run_driver(spec_g, d, checker, judge)
        cs = checks_by_id(out)
        # 曲げR3は高さ側の脚長2mmに収まらないため段3は fail になるが、
        # 段2必須集合（外形・板厚等）は通る。
        check("g: 低い高さでも stage2 pass・stage3 fail",
              code == 1 and out.get("stage2") == "pass"
              and out.get("stage3") == "fail",
              f"code={code} stage2={out.get('stage2')} stage3={out.get('stage3')}")
        check("g: 板厚測定値が 3.0",
              cs.get("thickness", {}).get("measured") == 3.0,
              str(cs.get("thickness")))

        # 座標軸の対応が違う仕様は対応外として弾かれる。
        spec_h = copy.deepcopy(base)
        spec_h["coordinate_system"]["axes"] = {"x": "width", "y": "length", "z": "height"}
        d = case_dir("h-axes")
        code, out = run_driver(spec_h, d, checker, judge)
        cs = checks_by_id(out)
        check("h: 軸対応の違う仕様を弾く",
              code == 1 and cs.get("supported_shape", {}).get("status") == "fail"
              and not (d / "out").exists(), f"code={code}")

        # (f) 段1チェッカ fail の仕様では生成へ進まず出力が作られない。
        d = case_dir("f")
        code, out = run_driver(load_example("invalid_tolerance_negative.json"),
                               d, checker, judge)
        check("f: 終了1・stage1 fail",
              code == 1 and out.get("stage1") == "fail",
              f"code={code} stage1={out.get('stage1')}")
        check("f: 出力が作られない", not (d / "out").exists())

    if failures:
        print(f"失敗: {len(failures)} 件 {failures}")
        return 1
    print("段2テスト全合格")
    return 0


if __name__ == "__main__":
    sys.exit(main())
