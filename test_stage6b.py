"""段6b。段6a の接触許可済みの対を使い、隙間拘束だけを独立に検査する。"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_stage6a import BACKEND_PYTHON, HERE, build, checks_by_id, load_example


class WorkerGap(unittest.TestCase):
    def test_missing_holes_key(self):
        spec = load_example("channel_spacer_bolt_assembly.json")
        part = {"kind": "part", "instance": "panel", "placement": spec["parts"][0]["placement"],
                "params": {"part_type": "flat_panel", "length_mm": 40,
                           "width_mm": 40, "thickness_mm": 2}}
        bolt = dict(spec["fasteners"][0], kind="fastener")
        gap = {"kind": "fastener_gap", "a": "bolt",
               "b": {"instance": "panel", "center_mm": [15, 20]}}
        request = {"instances": [part, bolt], "constraints": [gap],
                   "interference": {"min_gap_mm": 0}}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "request.json"
            path.write_text(json.dumps(request))
            proc = subprocess.run(
                [BACKEND_PYTHON, HERE / "worker.py", "assembly", "--request", path],
                capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
            self.assertIs(json.loads(proc.stdout)["constraints"][0]["hole_declared"], False)


class FastenerGap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.checker = build(HERE / "checker.sigil", tmp.name)
        cls.judge = build(HERE / "judge.sigil", tmp.name)

    def setUp(self):
        self.spec = load_example("channel_spacer_bolt_assembly.json")
        self.bolt = self.spec["fasteners"][0]
        self.gap = {"id": "fit", "kind": "fastener_gap", "a": "bolt",
                    "b": {"instance": "channel", "center_mm": [15, 20]},
                    "min_gap_mm": 0.20, "max_gap_mm": 0.30}
        self.spec["constraints"].append(self.gap)

    def execute(self, success):
        with tempfile.TemporaryDirectory() as tmp:
            for part in self.spec["parts"]:
                shutil.copy(HERE / "examples" / part["spec"]["path"], tmp)
            path = Path(tmp) / "assembly.json"
            path.write_text(json.dumps(self.spec, ensure_ascii=False))
            proc = subprocess.run(
                [sys.executable, HERE / "sumitsubo.py", path, "--checker", self.checker,
                 "--judge", self.judge, "--python", BACKEND_PYTHON],
                cwd=tmp, capture_output=True, text=True)
            out = json.loads(proc.stdout)
            checks = checks_by_id(out)
            failures = [c["reason"] for c in checks.values() if c["status"] == "fail"]
            self.assertEqual(proc.returncode == 0, success, failures or proc.stderr)
            self.assertEqual(out["overall"], "pass" if success else "fail", failures)
            return checks

    def reject(self, reason, key="constraint:fit"):
        check = self.execute(False)[key]
        self.assertEqual(check["status"], "fail")
        self.assertIn(reason, check["reason"])

    def test_contact_allowed(self):
        self.gap.update(min_gap_mm=0.25, max_gap_mm=0.25)
        check = self.execute(True)["constraint:fit"]
        self.assertEqual(check["status"], "pass")
        self.assertAlmostEqual(check["measured"]["gap_mm"], (4.5 - 4) / 2)

    def test_tight(self):
        self.bolt["occupied"]["shank_diameter_mm"] = 4.2
        self.reject("隙間不足")

    def test_loose(self):
        self.bolt["occupied"]["shank_diameter_mm"] = 3.8
        self.reject("隙間過大")

    def test_offset(self):
        self.bolt["placement"]["translation_mm"][0] += 0.1
        check = self.execute(False)["constraint:fit"]
        self.assertIn("隙間不足", check["reason"])
        self.assertAlmostEqual(check["measured"]["gap_mm"], 0.25 - 0.1)

    def test_tilt(self):
        self.bolt["placement"]["rotation"]["angle_deg"] = 179.99999
        self.reject("傾き")

    def test_no_overlap(self):
        self.bolt["placement"]["translation_mm"][2] = 40
        self.reject("重なり")

    def test_missing_hole(self):
        del self.gap["b"]
        self.reject("穴宣言", "assembly_constraints")

    def test_part_without_hole_declarations(self):
        shaft = next(p for p in load_example("flange_shaft_assembly.json")["parts"]
                     if p["instance"] == "shaft")
        shaft["placement"]["translation_mm"] = [200, 0, 0]
        self.spec["parts"].append(shaft)
        self.gap["b"]["instance"] = "shaft"
        self.reject("穴宣言")

    def test_center_within_tolerance(self):
        self.gap["b"]["center_mm"][0] += 0.0000005
        self.assertEqual(self.execute(True)["constraint:fit"]["status"], "pass")

    def test_unknown_hole(self):
        self.gap["b"]["center_mm"][0] += 0.01
        self.reject("穴宣言")

    def test_invalid_range(self):
        self.gap["min_gap_mm"] = 1
        self.reject("max_gap_mm", "assembly_constraints")

    def test_legacy(self):
        self.spec["constraints"].pop()
        checks = self.execute(True)
        self.assertEqual(checks["fastener_refs"]["status"], "pass")
        self.assertEqual(checks["fastener_gap"]["status"], "unverified")
        self.assertEqual(checks["fastener_gap"]["scope"], "optional")

    def test_schema(self):
        schema = (HERE / "docs/spec-schema.md").read_text()
        section = schema.split("## 段6b")[1]
        example = section.split("```json")[1].split("```")[0]
        self.assertEqual(json.loads(example), self.gap)


if __name__ == "__main__":
    unittest.main()
