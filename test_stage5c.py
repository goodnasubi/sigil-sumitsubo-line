#!/usr/bin/env python3
"""Sumitsubo 段5小段5cテスト（アセンブリ仕様と部品間干渉）。

前提は test_stage5a.py と同じ（SIGIL / SUMITSUBO_PYTHON）。
正常アセンブリでの合格と、宣言・配置を1つずつ壊した仕様での
理由付き不合格を確かめる。接触許可対の意味は ADR 0006 未決定事項5の
決定（混合・明示任意）: 距離0を許すことを基本とし、最小接触面積・
期待法線を宣言した場合は面積・向きまで検査する。
外部STEPのテスト素材はテスト内で小さく生成する（大きなバイナリは置かない）。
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


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def checks_by_id(out):
    return {c["id"]: c for c in out.get("checks", [])}


def pair_check(out, a, b):
    cs = checks_by_id(out)
    return cs.get(f"interference:{a}:{b}") or cs.get(f"interference:{b}:{a}") or {}


def main():
    if not SIGIL:
        print("NG: sigil が見つからない（PATH か環境変数 SIGIL）")
        return 1
    with tempfile.TemporaryDirectory(prefix="sumitsubo-test5c-") as tmp:
        checker = build(HERE / "checker.sigil", tmp)
        judge = build(HERE / "judge.sigil", tmp)
        example = json.loads(
            (HERE / "examples" / "sensor_mount_assembly.json").read_text(encoding="utf-8"))

        def case_dir(name):
            d = Path(tmp) / name
            d.mkdir()
            # 部品仕様をケースフォルダへ写し、参照ハッシュを実物に合わせる
            for fname in ("cover_plate.json", "mounting_bracket.json"):
                shutil.copy(HERE / "examples" / fname, d / fname)
            return d

        def make_spec(cwd, mutate=None):
            spec = copy.deepcopy(example)
            for part in spec["parts"]:
                part["spec"]["sha256"] = sha256_file(cwd / part["spec"]["path"])
            if mutate:
                mutate(spec)
            return spec

        def run_driver(spec, cwd, extra=(), spec_name="spec.json"):
            spec_path = Path(cwd) / spec_name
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

        def bracket_z(spec, z):
            spec["parts"][1]["placement"]["translation_mm"] = [0, 0, z]

        # (a) 正常例（examples/sensor_mount_assembly.json）: 2部品＋keepout箱で
        #     干渉検査合格、接触許可対は面積・法線まで検査、拘束も合格。
        d = case_dir("a")
        code, out = run_driver(example, d, spec_name="assembly.json")
        # 参照パスは仕様ファイル基準のため、写した部品仕様で解決できる
        cs = checks_by_id(out)
        pair = pair_check(out, "cover", "bracket")
        check("a: 終了0・stage1/stage5c/overall/conformance pass",
              code == 0 and all(out.get(k) == "pass" for k in
                                ("stage1", "stage5c", "overall", "conformance")),
              f"code={code} { {k: out.get(k) for k in ('stage1','stage5c','overall')} } {out.get('_stderr','')}")
        check("a: 接触許可対は touch・面積と法線を測定して pass",
              pair.get("status") == "pass"
              and pair.get("measured", {}).get("state") == "touch"
              and pair["measured"]["contact_area_mm2"] > 1000
              and pair["measured"]["contact_normal"] == [0.0, 0.0, 1.0]
              and pair["measured"]["closest_points_mm"] is not None,
              str(pair))
        check("a: keepout箱との対は前段で絞り込まれ clear・pass（上書きすきま5mm）",
              pair_check(out, "bracket", "keepout_zone").get("measured", {}).get("pruned_by_aabb") is True
              and pair_check(out, "bracket", "keepout_zone").get("status") == "pass"
              and pair_check(out, "bracket", "keepout_zone").get("declared", {}).get("min_gap_mm") == 5.0,
              str(pair_check(out, "bracket", "keepout_zone")))
        check("a: 面接触・同軸拘束 pass、部品単体適合は未検証表示",
              cs.get("constraint:bracket_on_cover", {}).get("status") == "pass"
              and cs.get("constraint:mount_hole_coaxial", {}).get("status") == "pass"
              and cs.get("part_conformance", {}).get("status") == "unverified"
              and out.get("part_conformance") == "unverified",
              str({k: cs.get(k, {}).get("status") for k in cs}))
        check("a: アセンブリSTEP/STLが宣言フォルダへ書き出される",
              (d / "out" / "sensor_mount.step").is_file()
              and (d / "out" / "sensor_mount.stl").is_file())

        # (b) 4状態: 干渉・許可なし接触・すきま不足・合格
        def state_case(name, mutate):
            d = case_dir(f"b-{name}")
            spec = make_spec(d, mutate)
            return run_driver(spec, d)

        def interfere(spec):
            bracket_z(spec, 1)  # カバー（z 0..2）と重なる
            spec["keepout_boxes"][0]["box_mm"] = {
                "min_mm": [0, 0, 1], "max_mm": [120, 80, 10]}  # 両部品と干渉
            spec["constraints"] = []
        code, out = state_case("interfere", interfere)
        pair = pair_check(out, "cover", "bracket")
        fail_pairs = [c for c in out.get("checks", [])
                      if c["id"].startswith("interference:") and c["status"] == "fail"]
        check("b-interfere: 終了1・state=interfere・交差体積が正",
              code == 1 and pair.get("status") == "fail"
              and pair.get("measured", {}).get("state") == "interfere"
              and pair["measured"]["intersection_volume_mm3"] > 0,
              f"code={code} {pair}")
        check("b-interfere: 最初の1件で止めず、干渉する全対が理由付きで返る",
              len(fail_pairs) == 3, str([c["id"] for c in fail_pairs]))

        def touch_not_allowed(spec):
            spec["interference"]["contact_allowed"] = []
            spec["constraints"] = []
        code, out = state_case("touch", touch_not_allowed)
        pair = pair_check(out, "cover", "bracket")
        check("b-touch: 許可なし接触（距離0・交差0）は不合格",
              code == 1 and pair.get("status") == "fail"
              and pair.get("measured", {}).get("state") == "touch"
              and pair["measured"]["intersection_volume_mm3"] == 0.0
              and pair["measured"]["min_distance_mm"] == 0.0,
              f"code={code} {pair}")

        def gap_short(spec):
            bracket_z(spec, 2.5)  # すきま0.5mm < 要求1.0mm
            spec["interference"]["contact_allowed"] = []
            spec["constraints"] = []
        code, out = state_case("gap-short", gap_short)
        pair = pair_check(out, "cover", "bracket")
        check("b-gap_short: すきま不足は不合格・最近点つき",
              code == 1 and pair.get("status") == "fail"
              and pair.get("measured", {}).get("state") == "gap_short"
              and abs(pair["measured"]["min_distance_mm"] - 0.5) < 1e-6
              and pair["measured"]["closest_points_mm"] is not None,
              f"code={code} {pair}")

        def clear(spec):
            bracket_z(spec, 4)  # すきま2mm >= 要求1.0mm
            spec["interference"]["contact_allowed"] = []
            spec["constraints"] = []
        code, out = state_case("clear", clear)
        pair = pair_check(out, "cover", "bracket")
        check("b-clear: すきま十分は合格・overall pass",
              code == 0 and out.get("overall") == "pass"
              and pair.get("measured", {}).get("state") == "clear",
              f"code={code} {pair}")

        # (c) 接触許可対の面積・法線宣言（未決定事項5の決定）
        def area_too_big(spec):
            spec["interference"]["contact_allowed"][0]["min_contact_area_mm2"] = 99999
        code, out = state_case("area", area_too_big)
        pair = pair_check(out, "cover", "bracket")
        check("c-area: 宣言した最小接触面積を満たさなければ不合格",
              code == 1 and pair.get("status") == "fail" and "接触面積" in pair.get("reason", ""),
              f"code={code} {pair}")

        def normal_wrong(spec):
            spec["interference"]["contact_allowed"][0]["contact_normal"] = [1, 0, 0]
        code, out = state_case("normal", normal_wrong)
        pair = pair_check(out, "cover", "bracket")
        check("c-normal: 期待法線と向きが違えば不合格",
              code == 1 and pair.get("status") == "fail" and "法線" in pair.get("reason", ""),
              f"code={code} {pair}")

        def contact_plain(spec):
            spec["interference"]["contact_allowed"] = [["cover", "bracket"]]
        code, out = state_case("plain", contact_plain)
        pair = pair_check(out, "cover", "bracket")
        check("c-plain: 面積・法線未宣言の接触許可は距離0許容で合格し、未検査を理由文に明示",
              code == 0 and pair.get("status") == "pass"
              and "未宣言のため検査していない" in pair.get("reason", ""),
              f"code={code} {pair}")

        # (d) 対ごとの上書き: すきま2mmでも上書き要求5mmなら不足
        def override_gap(spec):
            bracket_z(spec, 4)
            spec["interference"]["contact_allowed"] = []
            spec["interference"]["pair_overrides"] = [
                {"pair": ["cover", "bracket"], "min_gap_mm": 5.0}]
            spec["constraints"] = []
        code, out = state_case("override", override_gap)
        pair = pair_check(out, "cover", "bracket")
        check("d: 対ごとの上書きすきまを満たさなければ不合格",
              code == 1 and pair.get("status") == "fail"
              and pair.get("measured", {}).get("state") == "gap_short"
              and pair.get("declared", {}).get("min_gap_mm") == 5.0,
              f"code={code} {pair}")

        # (e) ハッシュ不一致・未宣言読み取りは生成前に弾く
        d = case_dir("e-part-hash")
        spec = make_spec(d)
        spec["parts"][0]["spec"]["sha256"] = "0" * 64
        code, out = run_driver(spec, d)
        check("e-part-hash: 部品仕様ハッシュ不一致は生成前に弾き、出力なし",
              code == 1 and checks_by_id(out).get(
                  "assembly_part_spec_hash", {}).get("status") == "fail"
              and not (d / "out").exists(),
              f"code={code} {out.get('checks')}")

        # 外部STEP素材をテスト内で小さく生成する（20mm立方体）
        ext_dir = case_dir("f-external")
        proc = subprocess.run(
            [BACKEND_PYTHON, "-c",
             "from build123d import Box, Pos, export_step;"
             "export_step(Pos(10,10,10)*Box(20,20,20), 'duct.step')"],
            cwd=ext_dir, capture_output=True, text=True)
        check("f: 外部STEP素材を生成できる", proc.returncode == 0, proc.stderr[-500:])
        duct = ext_dir / "duct.step"

        def with_external(spec, reads=True, sha=None):
            spec["external"] = [{
                "instance": "existing_duct",
                "step": {"path": "duct.step", "sha256": sha or sha256_file(duct)},
                "placement": {"translation_mm": [150, 0, 0],
                              "rotation": {"axis": [0, 0, 1], "angle_deg": 0}},
            }]
            if reads:
                spec["effects"]["reads"] = ["spec", "parts", "external_step"]

        spec = make_spec(ext_dir, lambda s: with_external(s, reads=False))
        code, out = run_driver(spec, ext_dir)
        check("e-external-undeclared: effects.reads 未宣言の外部STEPは生成前に弾く",
              code == 1 and out.get("stage1") == "fail" and not (ext_dir / "out").exists(),
              f"code={code} {out.get('checks')}")

        spec = make_spec(ext_dir, lambda s: with_external(s, sha="0" * 64))
        code, out = run_driver(spec, ext_dir)
        check("e-external-hash: 外部STEPハッシュ不一致は生成前に弾き、出力なし",
              code == 1 and checks_by_id(out).get(
                  "assembly_external_step_hash", {}).get("status") == "fail"
              and not (ext_dir / "out").exists(),
              f"code={code} {out.get('checks')}")

        # (f) 外部STEP keepout 正常系＋段4マニフェストの外部形状ハッシュ
        spec = make_spec(ext_dir, lambda s: with_external(s))
        code, out = run_driver(spec, ext_dir)
        pair = pair_check(out, "cover", "existing_duct")
        check("f: 外部STEP keepout と干渉せず overall pass",
              code == 0 and out.get("overall") == "pass"
              and pair.get("status") == "pass",
              f"code={code} {pair} {out.get('_stderr','')}")
        (ext_dir / "result.json").write_text(
            json.dumps(out, ensure_ascii=False), encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, str(HERE / "attest.py"), "manifest",
             "--spec", "spec.json", "--result", "result.json",
             "--out", "manifest.json", "--python", BACKEND_PYTHON],
            cwd=ext_dir, capture_output=True, text=True)
        check("f: manifest 終了0", proc.returncode == 0, proc.stderr)
        manifest = json.loads((ext_dir / "manifest.json").read_text(encoding="utf-8"))
        ext_shapes = (manifest.get("assembly") or {}).get("external_shapes") or []
        check("f: マニフェストに外部形状と部品仕様のハッシュが入る",
              len(ext_shapes) == 1
              and ext_shapes[0]["sha256"] == sha256_file(duct)
              and len((manifest.get("assembly") or {}).get("part_specs") or []) == 2,
              str(manifest.get("assembly")))
        for name in ("bundle.json", "revs.json", "lock.json", "allow.json"):
            (ext_dir / name).write_text('{"version":"v1","entries":[]}', encoding="utf-8")

        def verify_external():
            proc = subprocess.run(
                [sys.executable, str(HERE / "attest.py"), "verify",
                 "--manifest", "manifest.json", "--attest", "missing.attest.json",
                 "--spec", "spec.json", "--result", "result.json",
                 "--trust-bundle", "bundle.json", "--revocations", "revs.json",
                 "--lock", "lock.json", "--allowlist", "allow.json",
                 "--clock-error", "300"],
                cwd=ext_dir, capture_output=True, text=True)
            try:
                return proc.returncode, json.loads(proc.stdout)
            except ValueError:
                return proc.returncode, {"_stdout": proc.stdout, "_stderr": proc.stderr}

        code, out = verify_external()
        cs = checks_by_id(out)
        check("f: 改変前は外部形状・部品仕様の照合 pass（署名は未検証で終了2）",
              code == 2
              and cs.get("external_shape:existing_duct", {}).get("status") == "pass"
              and cs.get("part_spec:cover", {}).get("status") == "pass",
              f"code={code} {cs.get('external_shape:existing_duct')}")
        with open(duct, "ab") as f:
            f.write(b" ")
        code, out = verify_external()
        cs = checks_by_id(out)
        check("f: 外部STEP改変で external_shape fail・verified fail・終了1",
              code == 1 and out.get("verified") == "fail"
              and cs.get("external_shape:existing_duct", {}).get("status") == "fail",
              f"code={code} {cs.get('external_shape:existing_duct')}")

        # (g) 前段絞り込みあり/なしで対ごとの結果（状態・合否）が一致する
        d = case_dir("g-prune")
        spec = make_spec(d, clear)
        code1, out1 = run_driver(spec, d)
        code2, out2 = run_driver(spec, d, extra=("--no-prune",))

        def pair_results(out):
            return sorted(
                (c["id"], c["status"], c["measured"]["state"])
                for c in out.get("checks", []) if c["id"].startswith("interference:"))
        pruned1 = [c for c in out1.get("checks", [])
                   if c["id"].startswith("interference:")
                   and c["measured"].get("pruned_by_aabb")]
        pruned2 = [c for c in out2.get("checks", [])
                   if c["id"].startswith("interference:")
                   and c["measured"].get("pruned_by_aabb")]
        check("g: 絞り込みあり/なしで結果一致、絞り込み時は前段で外れた対がある",
              code1 == code2 == 0 and pair_results(out1) == pair_results(out2)
              and len(pruned1) > 0 and len(pruned2) == 0,
              f"{pair_results(out1)} vs {pair_results(out2)}")

        # (h) 拘束違反: 同軸ずれ＋面接触なし
        def constraint_violation(spec):
            spec["parts"][1]["placement"]["translation_mm"] = [5, 0, 10]
            spec["interference"]["contact_allowed"] = []
        code, out = state_case("constraint", constraint_violation)
        cs = checks_by_id(out)
        check("h: 同軸・面接触拘束の違反はどちらも理由付き不合格",
              code == 1
              and cs.get("constraint:bracket_on_cover", {}).get("status") == "fail"
              and cs.get("constraint:mount_hole_coaxial", {}).get("status") == "fail"
              and cs["constraint:mount_hole_coaxial"]["measured"]["axis_distance_mm"] > 1,
              f"code={code} {cs.get('constraint:mount_hole_coaxial')}")

        # (h2) 面接触拘束の境界: 許容差内の近接（0.005mm）でも向かい合う
        #      平面の重なりがあれば合格、辺だけの近接は不合格
        def near_face(spec):
            bracket_z(spec, 2.005)
            # 面積・法線宣言があると離れた接触許可対は不合格になるため外す
            spec["interference"]["contact_allowed"] = [["cover", "bracket"]]
        code, out = state_case("near-face", near_face)
        cs = checks_by_id(out)
        check("h2-near: 許容差内の近接で平面の重なりがあれば面接触合格",
              code == 0
              and cs.get("constraint:bracket_on_cover", {}).get("status") == "pass"
              and cs["constraint:bracket_on_cover"]["measured"]["contact_area_mm2"] > 1000,
              f"code={code} {cs.get('constraint:bracket_on_cover')}")

        def edge_near(spec):
            # ブラケットの footprint がカバーの端と辺で接する位置へずらす
            spec["parts"][1]["placement"]["translation_mm"] = [120, 0, 2.005]
            spec["interference"]["contact_allowed"] = []
            spec["constraints"] = [spec["constraints"][0]]
        code, out = state_case("edge-near", edge_near)
        cs = checks_by_id(out)
        check("h2-edge: 辺だけの近接は面接触不合格（面積0で合格にしない）",
              code == 1
              and cs.get("constraint:bracket_on_cover", {}).get("status") == "fail"
              and cs["constraint:bracket_on_cover"]["measured"]["contact_area_mm2"] == 0.0,
              f"code={code} {cs.get('constraint:bracket_on_cover')}")

        # (i) 効果境界: 通信・宣言外形式・宣言フォルダ外
        d = case_dir("i-effects")
        spec = make_spec(d, lambda s: s["effects"].update(network="allowed"))
        code, out = run_driver(spec, d)
        check("i-network: network が none でなければ生成へ進まない",
              code == 1 and not (d / "out").exists(), f"code={code}")
        spec = make_spec(d)
        code, out = run_driver(spec, d, extra=("--format", "pdf"))
        check("i-format: 宣言されていない書き出し形式は弾く",
              code == 1 and not (d / "out").exists(), f"code={code}")
        code, out = run_driver(spec, d, extra=("--out-dir", "elsewhere/"))
        check("i-out-dir: 宣言フォルダ外への書き出し要求は弾く",
              code == 1 and not (d / "out").exists()
              and not (d / "elsewhere").exists(), f"code={code}")

        # (j) 段1チェッカのアセンブリ宣言検査（重複・未知拘束・ハッシュ形式）
        def checker_case(name, mutate, check_id):
            d = case_dir(f"j-{name}")
            spec = make_spec(d, mutate)
            spec_path = d / "spec.json"
            spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
            proc = subprocess.run([checker, str(spec_path)],
                                  capture_output=True, text=True)
            try:
                out = json.loads(proc.stdout)
            except ValueError:
                out = {}
            cs = checks_by_id(out)
            check(f"j-{name}: 段1で {check_id} fail",
                  proc.returncode == 1 and out.get("stage1") == "fail"
                  and cs.get(check_id, {}).get("status") == "fail",
                  f"code={proc.returncode} {cs.get(check_id)}")

        checker_case("duplicate",
                     lambda s: s["parts"].append(copy.deepcopy(s["parts"][0])),
                     "assembly_parts")
        checker_case("bad-sha",
                     lambda s: s["parts"][0]["spec"].update(sha256="xyz"),
                     "assembly_parts")
        checker_case("unknown-constraint",
                     lambda s: s["constraints"].append(
                         {"id": "x", "kind": "parallel", "a": "cover", "b": "bracket"}),
                     "assembly_constraints")
        checker_case("contact-and-override",
                     lambda s: s["interference"]["pair_overrides"].append(
                         {"pair": ["bracket", "cover"], "min_gap_mm": 2.0}),
                     "assembly_interference")

        # (k) 回転配置: ブラケットを z軸180度回して同じ footprint に置く
        def rotated(spec):
            spec["parts"][1]["placement"] = {
                "translation_mm": [80, 40, 2],
                "rotation": {"axis": [0, 0, 1], "angle_deg": 180},
            }
            # ブラケットの穴 (70, 30) は回転後にカバーの穴 (10, 10) と重なる
            spec["constraints"][1]["b"] = {"instance": "bracket", "center_mm": [70, 30]}
        code, out = state_case("rotated", rotated)
        cs = checks_by_id(out)
        check("k: 回転配置でも干渉・面接触・同軸が合格する",
              code == 0 and out.get("overall") == "pass"
              and cs.get("constraint:mount_hole_coaxial", {}).get("status") == "pass",
              f"code={code} overall={out.get('overall')} "
              f"{cs.get('constraint:mount_hole_coaxial')}")

    if failures:
        print(f"失敗: {len(failures)} 件 {failures}")
        return 1
    print("段5cテスト全合格")
    return 0


if __name__ == "__main__":
    sys.exit(main())
