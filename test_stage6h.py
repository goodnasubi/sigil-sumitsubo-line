"""段6h。輪郭度の公差値は試験用の宣言値。"""
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_stage6a import BACKEND_PYTHON, HERE, build, checks_by_id, load_example

EXAMPLE = "round_flange_profile.json"
STEP_WORDS = ("LINE_PROFILE_TOLERANCE", "SURFACE_PROFILE_TOLERANCE")


class Profiles(unittest.TestCase):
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
        self.step = self.root / "out/round_flange_profile.step"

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

    def test_roundtrip(self):
        out, checks = self.run_driver("pass")
        self.assertEqual(out["geometric_tolerances"], self.spec["geometric_tolerances"])
        for tol in self.spec["geometric_tolerances"]:
            tid = tol["id"]
            self.assertEqual(checks[f"geometric_tolerance:{tid}"]["status"], "pass")
            self.assertEqual(checks[f"pmi_geometric_tolerance:{tid}"]["status"], "pass")
            self.assertEqual(checks[f"pmi_theoretical_feature:{tid}"]["status"], "unverified")
        self.assertEqual(checks["geometric_tolerance_physical"]["status"], "unverified")
        self.assertEqual(checks["pmi_item_counts"]["status"], "pass")
        for word in STEP_WORDS:
            self.assertIn(word, self.step.read_text())

    def test_ap214(self):
        del self.spec["pmi"]
        _, checks = self.run_driver("pass")
        self.assertIn("10303 214", self.step.read_text().split("ENDSEC;")[0])
        for tol in self.spec["geometric_tolerances"]:
            tid = tol["id"]
            self.assertEqual(checks[f"geometric_tolerance:{tid}"]["status"], "pass")
            self.assertNotIn(f"pmi_geometric_tolerance:{tid}", checks)

    def test_invalid_declarations(self):
        for index in (0, 1):
            for patch, reason in [
                ({"value_mm": 0}, "正"),
                ({"zone": "diameter"}, "zone"),
                ({"datums": ["B", "A"]}, "最大1"),
                ({"datums": ["X"]}, "未定義"),
                ({"datums": "B"}, "配列"),
                ({"feature": "unknown", "theoretical_feature": "unknown"}, "名前つき"),
                ({"theoretical_feature": "flange.bottom"}, "theoretical_feature"),
                ({"theoretical_feature": {}}, "theoretical_feature"),
                ({"kind": "flatness"}, "輪郭度専用"),
            ]:
                with self.subTest(index=index, patch=patch):
                    spec = copy.deepcopy(self.spec)
                    spec["geometric_tolerances"][index].update(patch)
                    self.assert_declaration_rejected(spec, reason)
            spec = copy.deepcopy(self.spec)
            tol = spec["geometric_tolerances"][index]
            spec["geometric_tolerances"].append(dict(tol, id="duplicate"))
            self.assert_declaration_rejected(spec, "重複")
            spec["geometric_tolerances"].pop()
            del tol["theoretical_feature"]
            self.assert_declaration_rejected(spec, "theoretical_feature")

    def test_attachment_target_must_be_plane_or_cylinder(self):
        # 付着先は型の名前つき形状要素（平面か円筒面）に限る。どちらでもない名前
        # （空・未知・他の型の要素・未宣言の穴や段）は段1と判定の両方が理由付きで弾く。
        bad_features = ("unknown", "base.top", "shaft:step1", "hole:nosuch", "hole:", "flange.outer.x")
        for index in (0, 1):
            for feature in bad_features:
                with self.subTest(index=index, feature=feature):
                    spec = copy.deepcopy(self.spec)
                    spec["geometric_tolerances"][index].update(
                        feature=feature, theoretical_feature=feature)
                    self.assert_declaration_rejected(spec, "名前つき形状要素に無い")
                    tol_id = spec["geometric_tolerances"][index]["id"]
                    _, checks = self.run_driver("fail", judged=self.spec_with_judge_feature(index, feature))
                    check = checks["geometric_tolerance:" + tol_id]
                    self.assertEqual(check["status"], "fail")
                    self.assertIn("名前つき形状要素に無い", check["reason"])
            with self.subTest(index=index, feature=""):
                spec = copy.deepcopy(self.spec)
                spec["geometric_tolerances"][index].update(feature="", theoretical_feature="")
                self.assert_declaration_rejected(spec, "feature")

    def spec_with_judge_feature(self, index, feature):
        """生成側は正しい宣言のまま、判定側の宣言だけ付着先を壊した判定仕様を返す。"""
        judged = copy.deepcopy(self.spec)
        judged["geometric_tolerances"][index].update(feature=feature, theoretical_feature=feature)
        return judged

    def test_plane_and_cylinder_targets_are_both_accepted(self):
        # 線の輪郭度を平面に、面の輪郭度を円筒面に付けても、付着先の種類としては受け付ける。
        spec = copy.deepcopy(self.spec)
        line, surface = spec["geometric_tolerances"]
        line.update(feature="flange.top", theoretical_feature="flange.top")
        surface.update(feature="flange.outer", theoretical_feature="flange.outer")
        code, checks = self.run_checker(spec)
        self.assertEqual(code, 0, checks["geometric_tolerances"])

    def test_judge_checks_theory(self):
        judged = copy.deepcopy(self.spec)
        for tol in judged["geometric_tolerances"]:
            tol["theoretical_feature"] = "flange.bottom"
        _, checks = self.run_driver("fail", judged)
        for tol in judged["geometric_tolerances"]:
            check = checks["geometric_tolerance:" + tol["id"]]
            self.assertEqual(check["status"], "fail")
            self.assertIn("theoretical_feature", check["reason"])

    def test_pmi_mismatch(self):
        for field in ("kind", "value_mm", "feature", "datums"):
            with self.subTest(field=field):
                judged = copy.deepcopy(self.spec)
                line, surface = judged["geometric_tolerances"]
                if field == "feature":
                    for tol in (line, surface):
                        tol.update(feature="flange.bottom", theoretical_feature="flange.bottom")
                elif field == "datums":
                    line["datums"], surface["datums"] = ["B"], []
                else:
                    line[field], surface[field] = surface[field], line[field]
                _, checks = self.run_driver("fail", judged)
                for tol in (line, surface):
                    self.assertEqual(checks["pmi_geometric_tolerance:" + tol["id"]]["status"], "fail")


if __name__ == "__main__":
    unittest.main()
