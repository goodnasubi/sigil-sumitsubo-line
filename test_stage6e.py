"""段6e。締結部品の参照・占有形状・配置のAP242往復。寸法・規格名はすべて試験用の宣言値。"""
import copy
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_stage6a import BACKEND_PYTHON, HERE, build, checks_by_id, load_example

ITEMS = ("bolt", "washer", "nut")


class FastenerAP242(unittest.TestCase):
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
        self.spec = load_example("assembly_ap242_fasteners.json")
        for part in self.spec["parts"]:
            shutil.copy(HERE / "examples" / part["spec"]["path"], self.root)
        self.step = self.root / "out/assembly_ap242_fasteners.step"

    def fastener(self, spec, name):
        return next(f for f in spec["fasteners"] if f["instance"] == name)

    def run_case(self, expected, judged=None):
        path = self.root / "assembly.json"
        path.write_text(json.dumps(self.spec, ensure_ascii=False))
        cmd = [sys.executable, HERE / "sumitsubo.py", path, "--checker", self.checker,
               "--judge", self.judge, "--python", BACKEND_PYTHON]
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
        return checks

    def assert_failed(self, checks, *keys, word="不一致"):
        for key in keys:
            self.assertEqual(checks[key]["status"], "fail", key)
            self.assertIn(word, checks[key]["reason"], key)
        self.assertEqual(checks["ap242_fasteners"]["status"], "fail")

    def test_roundtrip(self):
        checks = self.run_case("pass")
        header = self.step.read_text()
        self.assertIn("AP242_MANAGED_MODEL", header.split("ENDSEC;")[0])
        self.assertGreaterEqual(header.count("sumitsubo_f_"), 3)
        for name in ITEMS:
            for key in (f"ap242_fastener_ref:{name}:standard",
                        f"ap242_fastener_ref:{name}:designation",
                        f"ap242_fastener_ref:{name}:source",
                        f"ap242_fastener_occupied:{name}",
                        f"ap242_fastener_shape:{name}",
                        f"ap242_fastener_translation:{name}",
                        f"ap242_fastener_rotation:{name}"):
                self.assertEqual(checks[key]["status"], "pass", key)
        self.assertEqual(checks["ap242_fasteners"]["status"], "pass")
        self.assertEqual(checks["ap242_fastener_unwritten"]["status"], "unverified")
        for text in ("PMI", "ねじ", "座面", "六角面"):
            self.assertIn(text, checks["ap242_fastener_unwritten"]["reason"])
        self.assertEqual(checks["fastener_standard_values"]["status"], "unverified")
        self.assertEqual(checks["ap242_reader"]["status"], "unverified")
        # 既存の往復・干渉の結果は締結部品の書き出しで変わらない。
        for key in ("assembly_roundtrip", "assembly_ap242", "ap242_translation:spacer",
                    "ap242_ref:channel:sha256", "fastener_refs"):
            self.assertEqual(checks[key]["status"], "pass", key)

    def test_fasteners_not_in_part_roundtrip(self):
        checks = self.run_case("pass")
        measured = checks["assembly_roundtrip"]["measured"]
        self.assertEqual(measured["solid_count"], 2)
        self.assertEqual(sorted(c["instance"] for c in measured["components"]),
                         ["channel", "spacer"])
        self.assertEqual(len(measured["fastener_components"]), 3)

    def test_plain_ap242_keeps_fasteners_unwritten(self):
        self.spec["ap242"] = {}
        checks = self.run_case("pass")
        self.assertEqual(checks["ap242_fasteners"]["status"], "unverified")
        self.assertNotIn("ap242_fastener_shape:bolt", checks)
        self.assertNotIn("sumitsubo_f_", self.step.read_text())

    def test_legacy_ap214(self):
        del self.spec["ap242"]
        checks = self.run_case("pass")
        self.assertNotIn("assembly_ap242", checks)
        self.assertNotIn("ap242_fasteners", checks)
        self.assertIn("10303 214", self.step.read_text().split("ENDSEC;")[0])
        self.assertNotIn("sumitsubo_f_", self.step.read_text())

    def test_ap214_cannot_satisfy_fastener_roundtrip(self):
        judged = copy.deepcopy(self.spec)
        del self.spec["ap242"]
        checks = self.run_case("fail", judged)
        self.assertEqual(checks["assembly_ap242"]["status"], "fail")
        self.assertEqual(checks["ap242_fasteners"]["status"], "fail")
        self.assertEqual(checks["ap242_fastener_shape:bolt"]["status"], "fail")

    def test_reference_mismatch(self):
        for key, value in (("standard", "別の規格"), ("designation", "M5x20"),
                           ("source", "別の出典")):
            with self.subTest(key=key):
                judged = copy.deepcopy(self.spec)
                self.fastener(judged, "bolt")[key] = value
                checks = self.run_case("fail", judged)
                self.assert_failed(checks, f"ap242_fastener_ref:bolt:{key}")
                self.assertEqual(checks["ap242_fastener_ref:nut:standard"]["status"], "pass")

    def test_occupied_mismatch(self):
        cases = (("bolt", "head_diameter_mm", 8), ("bolt", "shank_length_mm", 21),
                 ("washer", "thickness_mm", 1.5), ("nut", "inner_diameter_mm", 4.6),
                 ("nut", "outer_diameter_mm", 13))
        for name, key, value in cases:
            with self.subTest(name=name, key=key):
                judged = copy.deepcopy(self.spec)
                self.fastener(judged, name)["occupied"][key] = value
                checks = self.run_case("fail", judged)
                self.assert_failed(checks, f"ap242_fastener_occupied:{name}",
                                   f"ap242_fastener_shape:{name}")

    def test_kind_mismatch(self):
        judged = copy.deepcopy(self.spec)
        judged_nut = self.fastener(judged, "nut")
        judged_nut["occupied"]["kind"] = "washer"
        checks = self.run_case("fail", judged)
        self.assert_failed(checks, "ap242_fastener_occupied:nut")

    def test_placement_mismatch(self):
        judged = copy.deepcopy(self.spec)
        self.fastener(judged, "washer")["placement"]["translation_mm"][2] += 1
        self.fastener(judged, "bolt")["placement"]["rotation"]["angle_deg"] = 0
        checks = self.run_case("fail", judged)
        self.assert_failed(checks, "ap242_fastener_translation:washer",
                           "ap242_fastener_rotation:bolt")
        self.assertEqual(checks["ap242_fastener_translation:nut"]["status"], "pass")

    def test_local_shift_of_solid(self):
        """形状だけを局所座標でずらした書き出し（体積・外形寸法は同じ）は、局所原点規約の範囲で落とす。"""
        wrapper = self.root / "shifted_python"
        wrapper.write_text(f"""#!/bin/sh
exec {BACKEND_PYTHON} -c '
import importlib.util, sys
spec = importlib.util.spec_from_file_location("worker", sys.argv[1])
w = importlib.util.module_from_spec(spec)
sys.modules["worker"] = w
spec.loader.exec_module(w)
orig = w.apply_placement
def shifted(shape, placement):
    from build123d import Compound, Pos
    if type(shape) is Compound and placement["translation_mm"] == [15, 20, 17]:
        shape = Compound([Pos(0, 0, 1) * solid for solid in shape.solids()])
    return orig(shape, placement)
w.apply_placement = shifted
sys.exit(w.main(sys.argv[2:]))
' "$@"
""")
        wrapper.chmod(0o755)
        path = self.root / "assembly.json"
        path.write_text(json.dumps(self.spec, ensure_ascii=False))
        proc = subprocess.run(
            [sys.executable, HERE / "sumitsubo.py", path, "--checker", self.checker,
             "--judge", self.judge, "--python", str(wrapper)],
            cwd=self.root, capture_output=True, text=True)
        out = json.loads(proc.stdout)
        checks = checks_by_id(out)
        self.assertEqual(out["overall"], "fail")
        self.assert_failed(checks, "ap242_fastener_shape:washer")
        self.assertIn("座標範囲", checks["ap242_fastener_shape:washer"]["reason"])
        for key in ("ap242_fastener_shape:bolt", "ap242_fastener_shape:nut",
                    "ap242_fastener_translation:washer", "ap242_fastener_occupied:washer"):
            self.assertEqual(checks[key]["status"], "pass", key)

    def test_invalid_shape(self):
        """読み戻した締結部品が無効なBRepなら、寸法が一致しても不合格にする。"""
        wrapper = self.root / "invalid_python"
        wrapper.write_text(f"""#!/bin/sh
exec {BACKEND_PYTHON} -c '
import importlib.util, sys
spec = importlib.util.spec_from_file_location("worker", sys.argv[1])
w = importlib.util.module_from_spec(spec)
sys.modules["worker"] = w
spec.loader.exec_module(w)
orig = w.read_fastener_components
def invalid(children):
    comps = orig(children)
    for c in comps:
        if c["instance"] == "nut":
            c["is_valid"] = False
    return comps
w.read_fastener_components = invalid
sys.exit(w.main(sys.argv[2:]))
' "$@"
""")
        wrapper.chmod(0o755)
        path = self.root / "assembly.json"
        path.write_text(json.dumps(self.spec, ensure_ascii=False))
        proc = subprocess.run(
            [sys.executable, HERE / "sumitsubo.py", path, "--checker", self.checker,
             "--judge", self.judge, "--python", str(wrapper)],
            cwd=self.root, capture_output=True, text=True)
        checks = checks_by_id(json.loads(proc.stdout))
        self.assert_failed(checks, "ap242_fastener_shape:nut")
        self.assertEqual(checks["ap242_fastener_shape:bolt"]["status"], "pass")

    def test_missing_reference(self):
        judged = copy.deepcopy(self.spec)
        extra = copy.deepcopy(self.fastener(judged, "nut"))
        extra["instance"] = "nut2"
        judged["fasteners"].append(extra)
        checks = self.run_case("fail", judged)
        for key in ("ap242_fastener_ref:nut2:standard", "ap242_fastener_occupied:nut2",
                    "ap242_fastener_shape:nut2", "ap242_fastener_translation:nut2"):
            self.assertEqual(checks[key]["status"], "fail", key)
            self.assertIn("欠落", checks[key]["reason"])
        self.assertEqual(checks["ap242_fasteners"]["status"], "fail")

    def test_unexpected_reference(self):
        judged = copy.deepcopy(self.spec)
        judged["fasteners"] = [f for f in judged["fasteners"] if f["instance"] != "nut"]
        checks = self.run_case("fail", judged)
        self.assertEqual(checks["ap242_fasteners"]["status"], "fail")

    def test_invalid_declarations(self):
        for value in ("true", 1, None, False, {"fasteners": True, "unknown": 1},
                      {"unknown": True}):
            with self.subTest(value=value):
                self.spec["ap242"] = {"fasteners": value} if not isinstance(value, dict) else value
                checks = self.run_case("fail")
                self.assertTrue(any(c["status"] == "fail" and "ap242" in c["reason"]
                                    for c in checks.values()))

    def test_flag_without_fasteners(self):
        self.spec["fasteners"] = []
        self.spec["interference"]["contact_allowed"] = [
            c for c in self.spec["interference"]["contact_allowed"]
            if not set(c["pair"]) & set(ITEMS)]
        self.spec["constraints"] = [c for c in self.spec["constraints"]
                                    if c["kind"] != "fastener_gap"]
        checks = self.run_case("fail")
        self.assertTrue(any(c["status"] == "fail" and "ap242.fasteners" in c["reason"]
                            for c in checks.values()))

    def test_judge_unknown_key(self):
        judged = copy.deepcopy(self.spec)
        judged["ap242"]["unknown"] = True
        checks = self.run_case("fail", judged)
        self.assertEqual(checks["assembly_ap242"]["status"], "fail")
        self.assertEqual(checks["ap242_fasteners"]["status"], "unverified")

    def test_existing_results_unchanged_by_fastener_roundtrip(self):
        enabled = self.run_case("pass")
        self.spec["ap242"] = {}
        plain = self.run_case("pass")
        for key, check in plain.items():
            if key.startswith(("ap242_fastener", "ap242_fasteners")):
                continue
            self.assertEqual(enabled[key]["status"], check["status"], key)
            if key == "assembly_roundtrip":
                for field in ("bbox_size_mm", "volume_mm3", "solid_count", "children"):
                    self.assertEqual(enabled[key]["measured"][field], check["measured"][field], field)
            else:
                self.assertEqual(enabled[key]["measured"], check["measured"], key)


if __name__ == "__main__":
    unittest.main()
