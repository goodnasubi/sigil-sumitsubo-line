"""段6f。幾何公差の種類拡張（真直度・真円度・円筒度）。値はすべて試験用の宣言値。"""
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_stage6a import BACKEND_PYTHON, HERE, build, checks_by_id, load_example

NEW_IDS = ("step2_straightness", "step1_circularity", "step2_cylindricity")
NEW_KINDS = ("straightness", "circularity", "cylindricity")


class FormTolerances(unittest.TestCase):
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
        self.spec = load_example("stepped_shaft_form_tolerances.json")
        self.step = self.root / "out/stepped_shaft_form.step"

    def tolerance(self, spec, tol_id):
        return next(t for t in spec["geometric_tolerances"] if t["id"] == tol_id)

    def run_driver(self, expected, judged=None, extra=()):
        path = self.root / "spec.json"
        path.write_text(json.dumps(self.spec, ensure_ascii=False))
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

    def test_roundtrip(self):
        out, checks = self.run_driver("pass")
        for tol_id in NEW_IDS:
            self.assertEqual(checks[f"geometric_tolerance:{tol_id}"]["status"], "pass", tol_id)
            self.assertEqual(checks[f"pmi_geometric_tolerance:{tol_id}"]["status"], "pass", tol_id)
        step = self.step.read_text()
        for word in ("STRAIGHTNESS_TOLERANCE", "ROUNDNESS_TOLERANCE", "CYLINDRICITY_TOLERANCE"):
            self.assertIn(word, step)
        self.assertEqual(checks["pmi_item_counts"]["status"], "pass")
        # 宣言の写しが結果JSONに入る。
        echoed = {t["id"]: t["kind"] for t in out["geometric_tolerances"]}
        for tol_id, kind in zip(NEW_IDS, NEW_KINDS):
            self.assertEqual(echoed[tol_id], kind)
        # 現物が公差内かは未検証と明示する。
        self.assertEqual(checks["geometric_tolerance_physical"]["status"], "unverified")
        # 既存の幾何公差の結果は変わらない。
        for tol_id in ("step1_coaxiality", "step3_coaxiality", "end_perpendicularity"):
            self.assertEqual(checks[f"geometric_tolerance:{tol_id}"]["status"], "pass", tol_id)
            self.assertEqual(checks[f"pmi_geometric_tolerance:{tol_id}"]["status"], "pass", tol_id)

    def test_legacy_ap214_keeps_model_check(self):
        del self.spec["pmi"]
        out, checks = self.run_driver("pass")
        for tol_id in NEW_IDS:
            self.assertEqual(checks[f"geometric_tolerance:{tol_id}"]["status"], "pass", tol_id)
            self.assertNotIn(f"pmi_geometric_tolerance:{tol_id}", checks)
        self.assertNotIn("STRAIGHTNESS_TOLERANCE", self.step.read_text())
        self.assertIn("10303 214", self.step.read_text().split("ENDSEC;")[0])

    def test_datum_on_form_tolerance_rejected(self):
        for tol_id in NEW_IDS:
            with self.subTest(tol_id=tol_id):
                spec = copy.deepcopy(self.spec)
                self.tolerance(spec, tol_id)["datums"] = ["A"]
                self.assert_declaration_rejected(spec, "データム")

    def test_unsuitable_feature_rejected(self):
        for tol_id in NEW_IDS:
            with self.subTest(tol_id=tol_id):
                spec = copy.deepcopy(self.spec)
                self.tolerance(spec, tol_id)["feature"] = "shaft.face0"
                self.assert_declaration_rejected(spec, "円筒形状")

    def test_unknown_feature_rejected(self):
        spec = copy.deepcopy(self.spec)
        self.tolerance(spec, "step1_circularity")["feature"] = "shaft:nosuch"
        self.assert_declaration_rejected(spec, "名前つき形状要素に無い")

    def test_zone_rejected(self):
        spec = copy.deepcopy(self.spec)
        self.tolerance(spec, "step2_straightness")["zone"] = "diameter"
        self.assert_declaration_rejected(spec, "zone")

    def test_non_positive_value_rejected(self):
        for value in (0, -0.01):
            with self.subTest(value=value):
                spec = copy.deepcopy(self.spec)
                self.tolerance(spec, "step2_cylindricity")["value_mm"] = value
                self.assert_declaration_rejected(spec, "正")

    def test_duplicate_rejected(self):
        spec = copy.deepcopy(self.spec)
        dup = copy.deepcopy(self.tolerance(spec, "step2_straightness"))
        dup["id"] = "step2_straightness_again"
        spec["geometric_tolerances"].append(dup)
        self.assert_declaration_rejected(spec, "重複")

    def test_out_of_scope_kinds_still_unsupported(self):
        for kind in ("angularity", "symmetry", "circular_runout", "total_runout",
                     "profile_of_a_line", "profile_of_a_surface"):
            with self.subTest(kind=kind):
                spec = copy.deepcopy(self.spec)
                self.tolerance(spec, "step2_straightness")["kind"] = kind
                self.assert_declaration_rejected(spec, "未対応の種類")

    def test_judge_rejects_broken_declaration(self):
        judged = copy.deepcopy(self.spec)
        self.tolerance(judged, "step2_straightness")["datums"] = ["A"]
        self.tolerance(judged, "step1_circularity")["feature"] = "shaft.face0"
        _out, checks = self.run_driver("fail", judged)
        self.assertEqual(checks["geometric_tolerance:step2_straightness"]["status"], "fail")
        self.assertIn("データム", checks["geometric_tolerance:step2_straightness"]["reason"])
        self.assertEqual(checks["geometric_tolerance:step1_circularity"]["status"], "fail")
        self.assertIn("円筒形状", checks["geometric_tolerance:step1_circularity"]["reason"])
        self.assertEqual(checks["geometric_tolerance:step2_cylindricity"]["status"], "pass")

    def test_judge_rejects_zone_on_form_tolerance(self):
        for zone in ("none", "diameter"):
            with self.subTest(zone=zone):
                judged = copy.deepcopy(self.spec)
                self.tolerance(judged, "step2_straightness")["zone"] = zone
                _out, checks = self.run_driver("fail", judged)
                check = checks["geometric_tolerance:step2_straightness"]
                self.assertEqual(check["status"], "fail")
                self.assertIn("zone", check["reason"])

    def test_judge_value_mismatch_fails_pmi(self):
        judged = copy.deepcopy(self.spec)
        for tol_id, value in (("step2_straightness", 0.2), ("step1_circularity", 0.3),
                              ("step2_cylindricity", 0.4)):
            self.tolerance(judged, tol_id)["value_mm"] = value
        _out, checks = self.run_driver("fail", judged)
        for tol_id in NEW_IDS:
            self.assertEqual(checks[f"pmi_geometric_tolerance:{tol_id}"]["status"], "fail", tol_id)

    def test_tampered_step(self):
        self.run_driver("pass")
        original = self.step.read_text(encoding="utf-8", errors="replace")
        for label, old, new, tol_id in (
                ("straightness-value", "LENGTH_MEASURE(2.E-02)", "LENGTH_MEASURE(2.E-01)",
                 "step2_straightness"),
                ("cylindricity-value", "LENGTH_MEASURE(1.5E-02)", "LENGTH_MEASURE(1.5E-01)",
                 "step2_cylindricity"),
                ("circularity-kind", "ROUNDNESS_TOLERANCE(", "STRAIGHTNESS_TOLERANCE(",
                 "step1_circularity")):
            with self.subTest(label=label):
                self.assertIn(old, original)
                tampered = self.root / f"tampered-{label}.step"
                tampered.write_text(original.replace(old, new, 1), encoding="utf-8")
                _out, checks = self.run_driver("fail", extra=("--measure-step", tampered))
                self.assertEqual(checks[f"pmi_geometric_tolerance:{tol_id}"]["status"], "fail")


if __name__ == "__main__":
    unittest.main()
