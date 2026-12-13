#!/usr/bin/env python3
"""Sumitsubo 段5小段5bテスト（材料カタログとK係数表）。

前提は test_stage5a.py と同じ（SIGIL / SUMITSUBO_PYTHON）。
正常仕様での合格と、宣言を1つずつ壊した仕様での理由付き不合格・未検証を確かめる。
未決定事項4の決定（明示宣言必須）: 出典なしK=0.5は既定値として自動適用せず、
material.k_factor {value, source} の明示宣言がカタログと一致した場合にだけ使う。
"""
import copy
import hashlib
import json
import math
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


def load_catalog():
    return json.loads((HERE / "materials" / "catalog.json").read_text(encoding="utf-8"))


def run_driver(spec, cwd, checker, judge, extra=()):
    spec_path = Path(cwd) / "spec.json"
    spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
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
    with tempfile.TemporaryDirectory(prefix="sumitsubo-test5b-") as tmp:
        checker = build(HERE / "checker.sigil", tmp)
        judge = build(HERE / "judge.sigil", tmp)
        base = load_example("mounting_bracket_catalog.json")
        catalog = load_catalog()

        def case_dir(name):
            d = Path(tmp) / name
            d.mkdir()
            return d

        def write_catalog(cwd, mutate=None):
            cat = copy.deepcopy(catalog)
            if mutate:
                mutate(cat)
            path = Path(cwd) / "catalog.json"
            path.write_text(json.dumps(cat, ensure_ascii=False), encoding="utf-8")
            return path

        # (a) カタログ参照の正常系: 直接密度なしでも密度・DXF展開幅が
        #     カタログ値から計算され、overall pass。K妥当性未検証表示が残る。
        d = case_dir("a")
        code, out = run_driver(base, d, checker, judge)
        cs = checks_by_id(out)
        check("a: 終了0・stage1/2/3/overall/conformance pass",
              code == 0 and all(out.get(k) == "pass" for k in
                                ("stage1", "stage2", "stage3", "overall", "conformance")),
              f"code={code} { {k: out.get(k) for k in ('stage1','stage2','stage3','overall')} }")
        mc = out.get("material_catalog") or {}
        check("a: material_catalog解決（id/version/密度/K/ハッシュ）",
              mc.get("id") == "aluminum_5052" and mc.get("version") == "1"
              and mc.get("density_g_cm3") == 2.68 and mc.get("k_factor") == 0.5
              and mc.get("k_status") == "resolved"
              and mc.get("sha256") == hashlib.sha256(
                  (HERE / "materials" / "catalog.json").read_bytes()).hexdigest(),
              str(mc))
        check("a: material_catalog/k_factor/mass/dxf pass、K妥当性未検証・出典なし表示",
              all(cs.get(cid, {}).get("status") == "pass"
                  for cid in ("material_catalog", "k_factor", "mass", "dxf_flat_pattern"))
              and "妥当性は未検証" in cs.get("k_factor", {}).get("reason", "")
              and "出典なし" in cs.get("k_factor", {}).get("reason", ""),
              str({cid: cs.get(cid) for cid in ("material_catalog", "k_factor")}))
        check("a: 質量はカタログ密度2.68で計算（仕様に直接密度なし）",
              "density_g_cm3" not in base["material"]
              and abs(cs["mass"]["measured"] - cs["volume"]["measured"] * 2.68) < 1e-6,
              f"mass={cs.get('mass')} volume={cs.get('volume')}")
        expected_flat = 40 + 30 - 2 * (3 + 3) + math.pi / 2 * (3 + 0.5 * 3)
        dxf = cs.get("dxf_flat_pattern", {}).get("measured") or {}
        check("a: DXF展開幅がカタログK=0.5の近似式と一致",
              abs(dxf.get("outline_size_mm", [0, 0])[1] - expected_flat) < 0.001,
              f"{dxf} expected={expected_flat}")
        (d / "result.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")

        # (b) カタログ値を変えると密度・展開幅が追随する（カタログが正本）。
        spec_b = copy.deepcopy(base)
        spec_b["material"]["k_factor"]["value"] = 0.4
        d = case_dir("b-custom-catalog")
        cat_path = write_catalog(d, lambda c: (
            c["materials"][0]["density"].update(value=2.70),
            c["materials"][0]["k_factor_table"][0].update(k_factor=0.4)))
        code, out = run_driver(spec_b, d, checker, judge,
                               extra=("--materials", str(cat_path)))
        cs = checks_by_id(out)
        expected_flat_b = 40 + 30 - 2 * (3 + 3) + math.pi / 2 * (3 + 0.4 * 3)
        dxf = cs.get("dxf_flat_pattern", {}).get("measured") or {}
        check("b: カスタムカタログ（密度2.70・K=0.4）で overall pass",
              code == 0 and out.get("overall") == "pass"
              and abs(cs["mass"]["measured"] - cs["volume"]["measured"] * 2.70) < 1e-6
              and abs(dxf.get("outline_size_mm", [0, 0])[1] - expected_flat_b) < 0.001,
              f"code={code} overall={out.get('overall')} dxf={dxf}")

        # (c) 段1で弾く系: 未宣言読み取り・版不一致・カタログ不在・
        #     直接密度の食い違い・K明示宣言の値/出典の食い違い。
        def stage1_fail(name, spec, extra=(), reason_part=""):
            d = case_dir(f"c-{name}")
            code, out = run_driver(spec, d, checker, judge, extra=extra)
            cs = checks_by_id(out)
            check(f"c-{name}: 終了1・stage1/material_catalog fail・出力なし",
                  code == 1 and out.get("stage1") == "fail"
                  and cs.get("material_catalog", {}).get("status") == "fail"
                  and reason_part in cs.get("material_catalog", {}).get("reason", "")
                  and not (d / "out").exists(),
                  f"code={code} {cs.get('material_catalog')}")

        spec = copy.deepcopy(base)
        spec["effects"]["reads"] = ["spec"]
        stage1_fail("undeclared", spec, reason_part="effects.reads")
        stage1_fail("undeclared-example",
                    load_example("invalid_material_catalog_undeclared.json"),
                    reason_part="effects.reads")
        spec = copy.deepcopy(base)
        spec["material"]["catalog"]["version"] = "2"
        stage1_fail("version", spec, reason_part="版が一致しない")
        stage1_fail("absent", base,
                    extra=("--materials", str(Path(tmp) / "no-such-catalog.json")),
                    reason_part="材料カタログが無い")
        spec = copy.deepcopy(base)
        spec["material"]["density_g_cm3"] = 2.70
        stage1_fail("density-mismatch", spec, reason_part="密度と食い違う")
        spec = copy.deepcopy(base)
        spec["material"]["k_factor"]["value"] = 0.4
        stage1_fail("k-value-mismatch", spec, reason_part="食い違う")
        spec = copy.deepcopy(base)
        spec["material"]["k_factor"]["source"] = "社内曲げ試験（2026-12-13）"
        stage1_fail("k-source-mismatch", spec, reason_part="食い違う")
        spec = copy.deepcopy(base)
        spec["material"]["catalog"]["id"] = "unknown_material"
        spec["material"]["name"] = "unknown_material"
        stage1_fail("unknown-id", spec, reason_part="材料idがカタログに無い")

        # (d) K明示宣言なし: 既定値で代用せず K・DXF は unverified、
        #     DXFファイルは書かれない（STEP/STLは生成される）。
        spec = copy.deepcopy(base)
        del spec["material"]["k_factor"]
        d = case_dir("d-k-undeclared")
        code, out = run_driver(spec, d, checker, judge)
        cs = checks_by_id(out)
        check("d: 終了0・k_factor/dxf unverified・stage3/overall unverified",
              code == 0 and cs.get("k_factor", {}).get("status") == "unverified"
              and cs.get("dxf_flat_pattern", {}).get("status") == "unverified"
              and out.get("stage3") == "unverified" and out.get("overall") == "unverified"
              and cs.get("material_catalog", {}).get("status") == "pass",
              f"code={code} {cs.get('k_factor')} {cs.get('dxf_flat_pattern')}")
        check("d: DXFは書かれず STEP はある",
              not (d / "out" / "mounting_bracket_catalog.dxf").exists()
              and (d / "out" / "mounting_bracket_catalog.step").is_file())

        # (e) 表の範囲外K（板厚範囲を狭めたカタログ）: unverified表示。
        d = case_dir("e-out-of-range")
        cat_path = write_catalog(
            d, lambda c: c["materials"][0]["k_factor_table"][0]["thickness_mm"].update(max=2.0))
        code, out = run_driver(base, d, checker, judge,
                               extra=("--materials", str(cat_path)))
        cs = checks_by_id(out)
        check("e: 範囲外Kは k_factor/dxf unverified・DXFなし・合格と偽らない",
              code == 0 and cs.get("k_factor", {}).get("status") == "unverified"
              and "範囲外" in cs.get("k_factor", {}).get("reason", "")
              and cs.get("dxf_flat_pattern", {}).get("status") == "unverified"
              and out.get("overall") == "unverified"
              and not (d / "out" / "mounting_bracket_catalog.dxf").exists(),
              f"code={code} {cs.get('k_factor')}")

        # (f) flat_panel のカタログ参照: 密度はカタログ、Kは対象外で overall pass。
        spec = load_example("cover_plate.json")
        del spec["material"]["density_g_cm3"]
        spec["material"]["catalog"] = {"id": "aluminum_5052", "version": "1"}
        spec["effects"]["reads"] = ["spec", "materials"]
        d = case_dir("f-flat-panel")
        code, out = run_driver(spec, d, checker, judge)
        cs = checks_by_id(out)
        check("f: flat_panel カタログ参照で overall pass・k_factor対象外表示",
              code == 0 and out.get("overall") == "pass"
              and cs.get("material_catalog", {}).get("status") == "pass"
              and cs.get("k_factor", {}).get("status") == "unverified"
              and cs.get("dxf_flat_pattern", {}).get("status") == "pass",
              f"code={code} overall={out.get('overall')} {cs.get('k_factor')}")

        # (g) 判定仕様だけカタログ版をずらすと material_catalog fail。
        spec = copy.deepcopy(base)
        spec["material"]["catalog"]["version"] = "2"
        d = case_dir("g-judge-spec")
        judge_spec = d / "judge_spec.json"
        judge_spec.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
        code, out = run_driver(base, d, checker, judge,
                               extra=("--judge-spec", str(judge_spec)))
        cs = checks_by_id(out)
        check("g: 判定仕様の版ずれは material_catalog fail",
              code == 1 and cs.get("material_catalog", {}).get("status") == "fail",
              f"code={code} {cs.get('material_catalog')}")

        # (h) 既存の非カタログ参照仕様は従来どおり overall pass
        #     （K妥当性未検証は表示のみで必須集合に入れない）。
        d = case_dir("h-legacy")
        code, out = run_driver(load_example("mounting_bracket.json"), d, checker, judge)
        cs = checks_by_id(out)
        check("h: 非参照仕様は overall pass・k_factor未検証表示",
              code == 0 and out.get("overall") == "pass"
              and cs.get("k_factor", {}).get("status") == "unverified"
              and out.get("material_catalog") is None,
              f"code={code} overall={out.get('overall')}")

        # (i) 段4マニフェストにカタログのハッシュが入り、改変で検証が落ちる。
        d = Path(tmp) / "a"
        cat_copy = d / "catalog.json"
        shutil.copy(HERE / "materials" / "catalog.json", cat_copy)
        proc = subprocess.run(
            [sys.executable, str(HERE / "attest.py"), "manifest",
             "--spec", "spec.json", "--result", "result.json",
             "--out", "manifest.json", "--materials", str(cat_copy),
             "--python", BACKEND_PYTHON],
            cwd=d, capture_output=True, text=True)
        check("i: manifest 終了0", proc.returncode == 0, proc.stderr)
        manifest = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
        mcat = manifest.get("material_catalog") or {}
        check("i: マニフェストにカタログ id/version/ハッシュ/密度/K",
              mcat.get("id") == "aluminum_5052" and mcat.get("version") == "1"
              and mcat.get("sha256") == hashlib.sha256(cat_copy.read_bytes()).hexdigest()
              and mcat.get("density_g_cm3") == 2.68 and mcat.get("k_factor") == 0.5
              and manifest.get("params", {}).get("k_factor") == 0.5,
              str(mcat))
        for name in ("bundle.json", "revs.json", "lock.json", "allow.json"):
            (d / name).write_text('{"version":"v1","entries":[]}', encoding="utf-8")

        def verify_catalog():
            proc = subprocess.run(
                [sys.executable, str(HERE / "attest.py"), "verify",
                 "--manifest", "manifest.json", "--attest", "missing.attest.json",
                 "--spec", "spec.json", "--result", "result.json",
                 "--trust-bundle", "bundle.json", "--revocations", "revs.json",
                 "--lock", "lock.json", "--allowlist", "allow.json",
                 "--materials", str(cat_copy), "--clock-error", "300"],
                cwd=d, capture_output=True, text=True)
            try:
                return proc.returncode, json.loads(proc.stdout)
            except ValueError:
                return proc.returncode, {"_stdout": proc.stdout, "_stderr": proc.stderr}

        code, out = verify_catalog()
        cs = checks_by_id(out)
        check("i: 改変前は material_catalog 照合 pass（署名は未検証で終了2）",
              code == 2 and cs.get("material_catalog", {}).get("status") == "pass",
              f"code={code} {cs.get('material_catalog')}")
        tampered = json.loads(cat_copy.read_text(encoding="utf-8"))
        tampered["materials"][0]["density"]["value"] = 9.99
        cat_copy.write_text(json.dumps(tampered, ensure_ascii=False), encoding="utf-8")
        code, out = verify_catalog()
        cs = checks_by_id(out)
        check("i: カタログ改変で material_catalog fail・verified fail・終了1",
              code == 1 and out.get("verified") == "fail"
              and cs.get("material_catalog", {}).get("status") == "fail",
              f"code={code} {cs.get('material_catalog')}")

    if failures:
        print(f"失敗: {len(failures)} 件 {failures}")
        return 1
    print("段5bテスト全合格")
    return 0


if __name__ == "__main__":
    sys.exit(main())
