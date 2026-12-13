"""段6d。寸法はすべて試験用の宣言値。規格値は未検証。"""
import copy
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_stage6a import BACKEND_PYTHON, HERE, build, checks_by_id, load_example


class FastenerStack(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.checker = build(HERE / "checker.sigil", tmp.name)
        cls.judge = build(HERE / "judge.sigil", tmp.name)

    def setUp(self):
        self.spec = load_example("channel_spacer_bolt_assembly.json")
        self.spec["interference"]["min_gap_mm"] = 0.1
        contacts = self.spec["interference"]["contact_allowed"]
        for kind, z, thickness, below in (("washer", 17, 1, "spacer"), ("nut", 18, 2, "washer")):
            self.spec["fasteners"].append({
                "instance": kind, "standard": "試験用独自仕様", "designation": kind + "-試験",
                "source": "出典なし",
                "occupied": {"kind": kind, "outer_diameter_mm": 12,
                             "inner_diameter_mm": 4.5, "thickness_mm": thickness},
                "placement": {"translation_mm": [15, 20, z],
                              "rotation": {"axis": [0, 0, 1], "angle_deg": 0}},
            })
            contacts.append({"pair": [below, kind], "min_contact_area_mm2": 1})
        self.nut = self.spec["fasteners"][-1]

    def execute(self, failure=None, judged=None):
        with tempfile.TemporaryDirectory() as tmp:
            for part in self.spec["parts"]:
                shutil.copy(HERE / "examples" / part["spec"]["path"], tmp)
            path = Path(tmp) / "assembly.json"
            path.write_text(json.dumps(self.spec, ensure_ascii=False))
            args = [sys.executable, HERE / "sumitsubo.py", path, "--checker", self.checker,
                    "--judge", self.judge, "--python", BACKEND_PYTHON]
            if judged:
                other = Path(tmp) / "judge.json"
                other.write_text(json.dumps(judged, ensure_ascii=False))
                args.extend(["--judge-spec", other])
            proc = subprocess.run(args, cwd=tmp, capture_output=True, text=True)
            self.assertTrue(proc.stdout, proc.stderr)
            out = json.loads(proc.stdout)
            checks = checks_by_id(out)
            reasons = " ".join(c["reason"] for c in checks.values() if c["status"] == "fail")
            self.assertEqual(proc.returncode == 0, failure is None, reasons or proc.stderr)
            self.assertEqual(out["overall"], "fail" if failure else "pass", reasons)
            if failure:
                self.assertIn(failure, reasons)
            return checks

    def test_stack(self):
        checks = self.execute()
        self.assertEqual(sum(k.startswith("interference:") for k in checks), 10)
        self.assertEqual(checks["fastener_refs"]["status"], "pass")
        std = checks["fastener_standard_values"]
        self.assertEqual((std["status"], std["scope"]), ("unverified", "optional"))
        self.assertIn("出典なし", std["reason"])
        for entry in self.spec["fasteners"][1:]:
            for key, value in entry["occupied"].items():
                if key != "kind":
                    check = checks[f"occupied:{entry['instance']}:{key}"]
                    self.assertEqual(check["status"], "pass")
                    self.assertAlmostEqual(check["measured"], value)

        # 測定時の指定を維持し、worker の実測値だけが違う場合も検出する。
        instances = checks["assembly_refs"]["measured"]
        nut = next(i for i in instances if i["instance"] == "nut")
        nut["occupied_sizes"]["thickness_mm"] = 1.5
        with tempfile.TemporaryDirectory() as tmp:
            spec = Path(tmp) / "spec.json"
            measured = Path(tmp) / "measured.json"
            spec.write_text(json.dumps(self.spec, ensure_ascii=False))
            measured.write_text(json.dumps({"ok": True, "mode": "assembly",
                                            "instances": instances}, ensure_ascii=False))
            result = subprocess.run([self.judge, spec, measured], capture_output=True, text=True)
            altered = checks_by_id(json.loads(result.stdout))
            self.assertEqual(altered["occupied:nut:thickness_mm"]["status"], "fail")
            self.assertEqual(altered["occupied:nut:inner_diameter_mm"]["status"], "pass")
            self.assertEqual(altered["fastener_refs"]["status"], "fail")

    def test_gap_requires_bolt(self):
        self.spec["constraints"].append({
            "id": "fit", "kind": "fastener_gap", "a": "nut",
            "b": {"instance": "channel", "center_mm": [15, 20]},
            "min_gap_mm": 0, "max_gap_mm": 1,
        })
        self.execute("bolt のみ")

    def test_invalid(self):
        occ = self.nut["occupied"]
        for key, value in (("kind", "unknown"), ("inner_diameter_mm", 12),
                           ("thickness_mm", True), ("head_height_mm", 1)):
            with self.subTest(key=key):
                self.nut["occupied"] = dict(occ, **{key: value})
                self.execute(key)
        del occ["outer_diameter_mm"]
        self.nut["occupied"] = occ
        self.execute("outer_diameter_mm")

    def test_interference(self):
        self.nut["placement"]["translation_mm"][2] = 17.5
        self.execute("交差体積が正")

    def test_contact(self):
        self.spec["interference"]["contact_allowed"].pop()
        self.execute("許可されていない接触")

    def test_mismatch(self):
        judged = copy.deepcopy(self.spec)
        judged["fasteners"][1]["occupied"]["inner_diameter_mm"] = 5
        checks = self.execute("inner_diameter_mm", judged)
        self.assertEqual(checks["occupied:washer:inner_diameter_mm"]["status"], "fail")
        self.assertEqual(checks["fastener_refs"]["status"], "fail")


if __name__ == "__main__":
    unittest.main()
