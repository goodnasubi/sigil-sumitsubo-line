"""段6c。実ファイルのスキーマ、配置・参照の往復と宣言境界。"""
import copy
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_stage6a import BACKEND_PYTHON, HERE, build, checks_by_id, load_example


class AssemblyAP242(unittest.TestCase):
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
        self.spec = load_example("assembly_ap242.json")
        for part in self.spec["parts"]:
            shutil.copy(HERE / "examples" / part["spec"]["path"], self.root)
        self.step = self.root / "out/assembly_ap242.step"

    def run_case(self, expected, judged=None, extra=()):
        path = self.root / "assembly.json"
        path.write_text(json.dumps(self.spec))
        cmd = [sys.executable, HERE / "sumitsubo.py", path, "--checker", self.checker,
               "--judge", self.judge, "--python", BACKEND_PYTHON, *extra]
        if judged is not None:
            other = self.root / "judge.json"
            other.write_text(json.dumps(judged))
            cmd.extend(["--judge-spec", other])
        proc = subprocess.run(cmd, cwd=self.root, capture_output=True, text=True)
        out = json.loads(proc.stdout)
        checks = checks_by_id(out)
        failures = [c["reason"] for c in checks.values() if c["status"] == "fail"]
        self.assertEqual(out["overall"], expected, failures or proc.stderr)
        self.assertEqual(proc.returncode, int(expected == "fail"))
        return checks

    def test_roundtrip(self):
        checks = self.run_case("pass")
        self.assertIn("AP242_MANAGED_MODEL", self.step.read_text().split("ENDSEC;")[0])
        for key in ("assembly_ap242", "assembly_roundtrip", "ap242_rotation:spacer",
                    "ap242_translation:spacer", "ap242_ref:channel:sha256"):
            self.assertEqual(checks[key]["status"], "pass")
        for key in ("pmi", "ap242_fasteners", "ap242_reader"):
            self.assertEqual(checks[key]["status"], "unverified")
        self.assertIn("OCCT", checks["ap242_reader"]["reason"])

    def test_panel_without_holes(self):
        panel = load_example("cover_plate.json")
        panel["holes"] = []
        path = self.root / "panel.json"
        path.write_text(json.dumps(panel))
        self.spec["parts"].append({
            "instance": "panel",
            "spec": {"path": path.name, "name": panel["name"], "version": panel["version"],
                     "sha256": hashlib.sha256(path.read_bytes()).hexdigest()},
            "placement": {"translation_mm": [300, 0, 0],
                          "rotation": {"axis": [0, 0, 1], "angle_deg": 90}},
        })
        checks = self.run_case("pass")
        for key in ("ap242_translation:panel", "ap242_rotation:panel", "ap242_ref:panel:sha256"):
            self.assertEqual(checks[key]["status"], "pass")

    def test_external_step(self):
        subprocess.run([BACKEND_PYTHON, "-c", """
from pathlib import Path
from build123d import Box, Compound, Pos, Rot, export_step, import_step

export_step(Pos(4, 5, 6) * Rot(X=30) * Box(2, 3, 4), "single.step")
assert not import_step("single.step").wrapped.Location().IsIdentity()
path = Path("multi.step")
export_step(Compound(children=[Box(1, 2, 3), Pos(5, 0, 0) * Box(1, 1, 1)]), path)
path.write_text(path.read_text().replace("PRODUCT('COMPOUND','COMPOUND',", "PRODUCT('','',"))
multi = import_step(path)
assert len(multi.solids()) == 2 and any(not child.label for child in multi.children)
"""], cwd=self.root, check=True)
        self.spec["effects"]["reads"].append("external_step")
        self.spec["external"] = []
        for name, x in (("single", 150), ("multi", 200)):
            path = self.root / f"{name}.step"
            self.spec["external"].append({
                "instance": name,
                "step": {"path": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()},
                "placement": {"translation_mm": [x, 0, 0],
                              "rotation": {"axis": [0, 0, 1], "angle_deg": 90}},
            })
        checks = self.run_case("pass")
        for name in ("single", "multi"):
            for key in ("ap242_translation", "ap242_rotation"):
                self.assertEqual(checks[f"{key}:{name}"]["status"], "pass")

    def test_unknown_judge_key(self):
        judged = copy.deepcopy(self.spec)
        judged["ap242"]["unknown"] = 1
        checks = self.run_case("fail", judged)
        self.assertEqual(checks["assembly_ap242"]["status"], "fail")

    def test_mismatch(self):
        judged = copy.deepcopy(self.spec)
        part = judged["parts"][1]
        part["placement"]["translation_mm"][0] += 1
        part["placement"]["rotation"]["angle_deg"] = -90
        part["spec"]["sha256"] = "0" * 64
        checks = self.run_case("fail", judged)
        for key in ("ap242_translation:spacer", "ap242_rotation:spacer",
                    "ap242_ref:spacer:sha256"):
            self.assertEqual(checks[key]["status"], "fail")
            self.assertIn("不一致", checks[key]["reason"])

    def test_legacy(self):
        del self.spec["ap242"]
        checks = self.run_case("pass")
        self.assertNotIn("assembly_ap242", checks)
        self.assertIn("10303 214", self.step.read_text().split("ENDSEC;")[0])

    def test_ap214_cannot_satisfy_ap242(self):
        judged = copy.deepcopy(self.spec)
        del self.spec["ap242"]
        checks = self.run_case("fail", judged)
        self.assertEqual(checks["assembly_ap242"]["status"], "fail")
        self.assertIn("AP242", checks["assembly_ap242"]["reason"])

    def test_invalid_declarations(self):
        for value in (None, True, {"unknown": 1}, {}):
            with self.subTest(value=value):
                self.spec["ap242"] = value
                if value == {}:
                    self.spec["effects"]["writes"].pop(0)
                checks = self.run_case("fail")
                self.assertTrue(any(c["status"] == "fail" and "ap242" in c["reason"]
                                    for c in checks.values()), checks)
                self.assertFalse(self.step.exists())

    def test_undeclared_format(self):
        del self.spec["ap242"]
        checks = self.run_case("fail", extra=("--format", "ap242"))
        self.assertTrue(any(c["status"] == "fail" and "ap242" in c["reason"]
                            for c in checks.values()))
        self.assertFalse(self.step.exists())


if __name__ == "__main__":
    unittest.main()
