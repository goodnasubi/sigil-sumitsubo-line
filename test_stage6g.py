"""段6g。幾何公差の種類拡張2（傾斜度・対称度・円周振れ・全振れ）。値はすべて試験用の宣言値。"""
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_stage6a import BACKEND_PYTHON, HERE, build, checks_by_id, load_example

NEW_IDS = ("top_angularity", "bolt_symmetry", "outer_circular_runout", "outer_total_runout")
NEW_KINDS = ("angularity", "symmetry", "circular_runout", "total_runout")
EXAMPLE = "round_flange_orientation_runout.json"


class OrientationAndRunout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.checker = build(HERE / "checker.sigil", tmp.name)
        cls.judge = build(HERE / "judge.sigil", tmp.name)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.spec = load_example(EXAMPLE)
        self.step = self.root / "out/round_flange_orientation_runout.step"

    def tolerance(self, spec, tol_id):
        return next(t for t in spec["geometric_tolerances"] if t["id"] == tol_id)

    def run_driver(self, expected, judged=None, extra=(), spec=None):
        path = self.root / "spec.json"
        path.write_text(json.dumps(spec or self.spec, ensure_ascii=False))
        cmd = [sys.executable, HERE / "sumitsubo.py", path, "--checker", self.checker,
               "--judge", self.judge, "--python", BACKEND_PYTHON, *extra]
        if judged is not None:
            other = self.root / "judge.json"
            other.write_text(json.dumps(judged, ensure_ascii=False))
            cmd.extend(["--judge-spec", other])
        proc = subprocess.run(cmd, cwd=self.root, capture_output=True, text=True)
        self.assertTrue(proc.stdout, proc.stderr)
        out = json.loads(proc.stdout)
        checks = checks_by_id(out)
        failures = [c["reason"] for c in checks.values() if c["status"] == "fail"]
        self.assertEqual(out["overall"], expected, failures or proc.stderr)
        self.assertEqual(proc.returncode, int(expected == "fail"))
        return out, checks

    def run_checker(self, spec):
        path = self.root / "checker_spec.json"
        path.write_text(json.dumps(spec, ensure_ascii=False))
        proc = subprocess.run([self.checker, str(path)], capture_output=True, text=True)
        self.assertTrue(proc.stdout, proc.stderr)
        out = json.loads(proc.stdout)
        return proc.returncode, checks_by_id(out)

    def assert_declaration_rejected(self, spec, word):
        code, checks = self.run_checker(spec)
        self.assertEqual(code, 1)
        self.assertEqual(checks["geometric_tolerances"]["status"], "fail")
        self.assertIn(word, checks["geometric_tolerances"]["reason"])

    # ---- 正常系 ----

    def test_roundtrip(self):
        out, checks = self.run_driver("pass")
        for tol_id in NEW_IDS:
            self.assertEqual(checks[f"geometric_tolerance:{tol_id}"]["status"], "pass", tol_id)
            self.assertEqual(checks[f"pmi_geometric_tolerance:{tol_id}"]["status"], "pass", tol_id)
        step = self.step.read_text()
        for word in STEP_WORDS:
            self.assertIn(word, step)
        self.assertEqual(checks["pmi_item_counts"]["status"], "pass")
        # 宣言の写し（理論角度を含む）が結果JSONに入る。
        echoed = {t["id"]: t for t in out["geometric_tolerances"]}
        for tol_id, kind in zip(NEW_IDS, NEW_KINDS):
            self.assertEqual(echoed[tol_id]["kind"], kind)
        self.assertEqual(echoed["top_angularity"]["angle_deg"], 90)
        # 現物が公差内かは未検証と明示する。
        self.assertEqual(checks["geometric_tolerance_physical"]["status"], "unverified")
        # 理論角度はSTEPに書けないため、PMI照合の対象外と明示する（合格と偽らない）。
        angle = checks["pmi_theoretical_angle:top_angularity"]
        self.assertEqual(angle["status"], "unverified")
        self.assertIn("書けない", angle["reason"])

    def test_legacy_ap214_keeps_model_check(self):
        del self.spec["pmi"]
        out, checks = self.run_driver("pass")
        for tol_id in NEW_IDS:
            self.assertEqual(checks[f"geometric_tolerance:{tol_id}"]["status"], "pass", tol_id)
            self.assertNotIn(f"pmi_geometric_tolerance:{tol_id}", checks)
        self.assertNotIn("pmi_theoretical_angle:top_angularity", checks)
        text = self.step.read_text()
        for word in STEP_WORDS:
            self.assertNotIn(word, text)
        self.assertIn("10303 214", text.split("ENDSEC;")[0])

    def test_existing_example_unchanged(self):
        out, checks = self.run_driver("pass", spec=load_example("round_flange.json"))
        for tol_id in ("bottom_flatness", "top_parallelism", "bore_perpendicularity",
                       "bolt_hole_position"):
            self.assertEqual(checks[f"geometric_tolerance:{tol_id}"]["status"], "pass", tol_id)
            self.assertEqual(checks[f"pmi_geometric_tolerance:{tol_id}"]["status"], "pass", tol_id)

    # ---- 段1の宣言検査 ----

    def test_angularity_needs_valid_angle(self):
        for label, mutate, word in (
                ("missing", lambda t: t.pop("angle_deg"), "angle_deg"),
                ("zero", lambda t: t.__setitem__("angle_deg", 0), "90 以下"),
                ("negative", lambda t: t.__setitem__("angle_deg", -10), "90 以下"),
                ("over90", lambda t: t.__setitem__("angle_deg", 91), "90 以下"),
                ("string", lambda t: t.__setitem__("angle_deg", "45"), "angle_deg")):
            with self.subTest(label=label):
                spec = copy.deepcopy(self.spec)
                mutate(self.tolerance(spec, "top_angularity"))
                self.assert_declaration_rejected(spec, word)

    def test_angle_only_on_angularity(self):
        for tol_id in NEW_IDS[1:]:
            with self.subTest(tol_id=tol_id):
                spec = copy.deepcopy(self.spec)
                self.tolerance(spec, tol_id)["angle_deg"] = 90
                self.assert_declaration_rejected(spec, "angle_deg")

    def test_datum_required_exactly_one(self):
        for tol_id in NEW_IDS:
            for datums, word in (([], "データム"), (["B", "B"], "datums")):
                with self.subTest(tol_id=tol_id, datums=datums):
                    spec = copy.deepcopy(self.spec)
                    self.tolerance(spec, tol_id)["datums"] = datums
                    self.assert_declaration_rejected(spec, word)
        spec = copy.deepcopy(self.spec)
        del self.tolerance(spec, "bolt_symmetry")["datums"]
        self.assert_declaration_rejected(spec, "データムがちょうど1つ必要")
        spec = copy.deepcopy(self.spec)
        spec["datums"].append({"id": "A", "feature": "flange.bottom"})
        self.tolerance(spec, "outer_circular_runout")["datums"] = ["A", "B"]
        self.assert_declaration_rejected(spec, "データムがちょうど1つ必要")

    def test_datum_kinds(self):
        spec = copy.deepcopy(self.spec)
        spec["datums"].append({"id": "A", "feature": "flange.bottom"})
        # 傾斜度は平面データムも受ける。対称度・振れは軸データムに限る。
        self.tolerance(spec, "top_angularity")["datums"] = ["A"]
        self.tolerance(spec, "top_angularity")["angle_deg"] = 45
        code, _checks = self.run_checker(spec)
        self.assertEqual(code, 0)
        for tol_id in NEW_IDS[1:]:
            with self.subTest(tol_id=tol_id):
                bad = copy.deepcopy(spec)
                self.tolerance(bad, tol_id)["datums"] = ["A"]
                self.assert_declaration_rejected(bad, "軸")

    def test_attachment_kinds(self):
        for tol_id in NEW_IDS[1:]:
            with self.subTest(tol_id=tol_id):
                spec = copy.deepcopy(self.spec)
                self.tolerance(spec, tol_id)["feature"] = "flange.top"
                self.assert_declaration_rejected(spec, "円筒形状")

    def test_unknown_feature_and_self_datum_rejected(self):
        spec = copy.deepcopy(self.spec)
        self.tolerance(spec, "top_angularity")["feature"] = "flange.nosuch"
        self.assert_declaration_rejected(spec, "名前つき形状要素に無い")
        spec = copy.deepcopy(self.spec)
        self.tolerance(spec, "top_angularity")["feature"] = "hole:bore"
        self.assert_declaration_rejected(spec, "付着先自身")

    def test_zone_rejected(self):
        for tol_id in NEW_IDS:
            with self.subTest(tol_id=tol_id):
                spec = copy.deepcopy(self.spec)
                self.tolerance(spec, tol_id)["zone"] = "diameter"
                self.assert_declaration_rejected(spec, "zone")

    def test_non_positive_value_and_duplicate_rejected(self):
        spec = copy.deepcopy(self.spec)
        self.tolerance(spec, "bolt_symmetry")["value_mm"] = 0
        self.assert_declaration_rejected(spec, "正")
        spec = copy.deepcopy(self.spec)
        dup = copy.deepcopy(self.tolerance(spec, "outer_total_runout"))
        dup["id"] = "outer_total_runout_again"
        spec["geometric_tolerances"].append(dup)
        self.assert_declaration_rejected(spec, "重複")

    def test_profile_kinds_stay_unsupported(self):
        for kind in ("profile_of_a_line", "profile_of_a_surface"):
            with self.subTest(kind=kind):
                spec = copy.deepcopy(self.spec)
                self.tolerance(spec, "outer_total_runout")["kind"] = kind
                self.assert_declaration_rejected(spec, "未対応の種類")
                self.assert_declaration_rejected(spec, "輪郭度")

    # ---- 判定器（別経路の宣言）----

    def test_judge_rejects_nominal_angle_mismatch(self):
        # 面とデータム軸は公称90度。宣言45度は公称形状と合わない。
        judged = copy.deepcopy(self.spec)
        self.tolerance(judged, "top_angularity")["angle_deg"] = 45
        _out, checks = self.run_driver("fail", judged)
        check = checks["geometric_tolerance:top_angularity"]
        self.assertEqual(check["status"], "fail")
        self.assertIn("angle_deg", check["reason"])

    def test_angularity_axis_to_axis_nominal(self):
        # ボルト穴軸とボア軸は平行（公称0度）。45度や90度の宣言は公称と合わない。
        for angle in (45, 90):
            with self.subTest(angle=angle):
                spec = copy.deepcopy(self.spec)
                spec["geometric_tolerances"].append({
                    "id": "bolt_angularity", "kind": "angularity", "feature": "hole:bolt_holes",
                    "value_mm": 0.1, "angle_deg": angle, "datums": ["B"]})
                _out, checks = self.run_driver("fail", spec=spec)
                self.assertEqual(checks["geometric_tolerance:bolt_angularity"]["status"], "fail")

    def test_judge_rejects_zone_and_stray_angle(self):
        for tol_id in NEW_IDS:
            with self.subTest(tol_id=tol_id):
                judged = copy.deepcopy(self.spec)
                self.tolerance(judged, tol_id)["zone"] = "none"
                _out, checks = self.run_driver("fail", judged)
                check = checks[f"geometric_tolerance:{tol_id}"]
                self.assertEqual(check["status"], "fail")
                self.assertIn("zone", check["reason"])
        judged = copy.deepcopy(self.spec)
        self.tolerance(judged, "bolt_symmetry")["angle_deg"] = 90
        _out, checks = self.run_driver("fail", judged)
        self.assertEqual(checks["geometric_tolerance:bolt_symmetry"]["status"], "fail")
        judged = copy.deepcopy(self.spec)
        del self.tolerance(judged, "top_angularity")["angle_deg"]
        _out, checks = self.run_driver("fail", judged)
        self.assertEqual(checks["geometric_tolerance:top_angularity"]["status"], "fail")

    def test_judge_rejects_broken_declarations(self):
        judged = copy.deepcopy(self.spec)
        self.tolerance(judged, "bolt_symmetry")["datums"] = []
        self.tolerance(judged, "outer_circular_runout")["feature"] = "flange.top"
        judged["datums"].append({"id": "A", "feature": "flange.bottom"})
        self.tolerance(judged, "outer_total_runout")["datums"] = ["A"]
        _out, checks = self.run_driver("fail", judged)
        self.assertEqual(checks["geometric_tolerance:bolt_symmetry"]["status"], "fail")
        self.assertEqual(checks["geometric_tolerance:outer_circular_runout"]["status"], "fail")
        self.assertIn("円筒形状", checks["geometric_tolerance:outer_circular_runout"]["reason"])
        self.assertEqual(checks["geometric_tolerance:outer_total_runout"]["status"], "fail")
        self.assertEqual(checks["geometric_tolerance:top_angularity"]["status"], "pass")

    def test_symmetry_detects_asymmetric_pattern(self):
        spec = copy.deepcopy(self.spec)
        bolt = next(h for h in spec["holes"] if h["id"] == "bolt_holes")
        # 円周上3等分の配置は点対称でなく、チェッカ（PCD・等間隔）は通る。
        bolt["centers_mm"] = [[70.0, 40.0], [25.0, 65.980762], [25.0, 14.019238]]
        _out, checks = self.run_driver("fail", spec=spec)
        check = checks["geometric_tolerance:bolt_symmetry"]
        self.assertEqual(check["status"], "fail")
        self.assertIn("反対側", check["reason"])
        self.assertEqual(checks["geometric_tolerance:top_angularity"]["status"], "pass")

    def test_judge_value_mismatch_fails_pmi(self):
        judged = copy.deepcopy(self.spec)
        for tol_id in NEW_IDS:
            self.tolerance(judged, tol_id)["value_mm"] = 0.5
        _out, checks = self.run_driver("fail", judged)
        for tol_id in NEW_IDS:
            self.assertEqual(checks[f"pmi_geometric_tolerance:{tol_id}"]["status"], "fail", tol_id)

    def test_judge_datum_ref_mismatch_fails_pmi(self):
        judged = copy.deepcopy(self.spec)
        judged["datums"].append({"id": "C", "feature": "hole:bore"})
        self.tolerance(judged, "outer_total_runout")["datums"] = ["C"]
        _out, checks = self.run_driver("fail", judged)
        self.assertEqual(checks["pmi_geometric_tolerance:outer_total_runout"]["status"], "fail")

    def test_tampered_step(self):
        self.run_driver("pass")
        original = self.step.read_text(encoding="utf-8", errors="replace")
        for label, old, new, tol_id in TAMPERS:
            with self.subTest(label=label):
                self.assertIn(old, original)
                tampered = self.root / f"tampered-{label}.step"
                tampered.write_text(original.replace(old, new, 1), encoding="utf-8")
                _out, checks = self.run_driver("fail", extra=("--measure-step", tampered))
                self.assertEqual(checks[f"pmi_geometric_tolerance:{tol_id}"]["status"], "fail")


STEP_WORDS = ("ANGULARITY_TOLERANCE", "SYMMETRY_TOLERANCE", "CIRCULAR_RUNOUT_TOLERANCE",
              "TOTAL_RUNOUT_TOLERANCE")
TAMPERS = (
    ("total-runout-value", "LENGTH_MEASURE(8.E-02)", "LENGTH_MEASURE(8.E-01)", "outer_total_runout"),
    ("circular-runout-value", "LENGTH_MEASURE(5.E-02)", "LENGTH_MEASURE(5.E-01)",
     "outer_circular_runout"),
    ("total-runout-kind", "TOTAL_RUNOUT_TOLERANCE(", "CIRCULAR_RUNOUT_TOLERANCE(",
     "outer_total_runout"),
    ("angularity-kind", "ANGULARITY_TOLERANCE(", "SYMMETRY_TOLERANCE(", "top_angularity"),
)


if __name__ == "__main__":
    unittest.main()
