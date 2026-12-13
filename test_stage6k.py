"""段6k。占有形状に付着した締結部品PMIをAP242から読み戻して照合する。"""
import shutil
import tempfile
import unittest
from pathlib import Path

import test_stage6j
from test_stage6a import BACKEND_PYTHON, HERE, build, load_example


class FastenerPMI(unittest.TestCase):
    run_case = test_stage6j.AssemblyPartPMI.run_case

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
        self.spec = load_example("assembly_ap242_fastener_pmi.json")
        for part in self.spec["parts"]:
            shutil.copy(HERE / "examples" / part["spec"]["path"], self.root)
        self.step = self.root / "out/assembly_ap242_fastener_pmi.step"

    def test_roundtrip(self):
        _, checks = self.run_case("pass")
        step = self.step.read_text()
        self.assertEqual(step.count("DIMENSIONAL_SIZE("), 6)
        self.assertEqual(step.count("DIMENSIONAL_LOCATION("), 4)
        self.assertEqual(checks["ap242_fastener_pmi"]["status"], "pass")
        for f in self.spec["fasteners"]:
            for key, value in f["occupied"].items():
                if key != "kind":
                    check = checks[f"ap242_fastener_pmi:{f['instance']}:{key}"]
                    self.assertEqual(check["scope"], "stage6k")
                    self.assertEqual(check["status"], "pass")
                    self.assertEqual(check["measured"], value)
        limits = checks["ap242_fastener_unwritten"]
        self.assertEqual(limits["status"], "unverified")
        for term in ("ねじ山", "座面", "六角面", "規格値", "注記自由文", "図形PMI", "他の読み手"):
            self.assertIn(term, limits["reason"])

    def test_combined(self):
        self.spec["ap242"]["part_pmi"] = True
        _, checks = self.run_case("pass")
        for key in ("ap242_fasteners", "ap242_part_pmi", "ap242_fastener_pmi"):
            self.assertEqual(checks[key]["status"], "pass")

    def check_changed_readback(self, change, failed):
        # 製品名・形状を保ったまま、読み戻したPMIだけを変更する。
        wrapper = self.root / "changed_pmi"
        wrapper.write_text(f"""#!/bin/sh
exec "{BACKEND_PYTHON}" -c '
import importlib.util, sys
spec = importlib.util.spec_from_file_location("worker", sys.argv[1])
w = importlib.util.module_from_spec(spec)
sys.modules["worker"] = w
spec.loader.exec_module(w)
orig = w.read_assembly_part_pmi
def changed(*args):
    result = orig(*args)
    {change}
    return result
w.read_assembly_part_pmi = changed
sys.exit(w.main(sys.argv[2:]))
' "$@"
""")
        wrapper.chmod(0o755)
        _, checks = self.run_case("fail", python_bin=wrapper)
        self.assertEqual(checks[f"ap242_fastener_pmi:{failed}"]["status"], "fail")
        self.assertEqual(checks["ap242_fastener_pmi"]["status"], "fail")
        self.assertEqual(checks["ap242_fastener_pmi:washer:thickness_mm"]["status"], "pass")
        self.assertEqual(checks["ap242_fasteners"]["status"], "pass")

    def test_wrong_value(self):
        self.check_changed_readback('result["fasteners"]["bolt"]["head_height_mm"] += 0.5',
                                    "bolt:head_height_mm")

    def test_missing_item(self):
        self.check_changed_readback('del result["fasteners"]["nut"]["thickness_mm"]',
                                    "nut:thickness_mm")

    def test_legacy(self):
        for flags in (None, {}, {"fasteners": True}, {"part_pmi": True},
                      {"fasteners": True, "part_pmi": True}):
            with self.subTest(flags=flags):
                if flags is None:
                    del self.spec["ap242"]
                else:
                    self.spec["ap242"] = flags
                _, checks = self.run_case("pass")
                self.assertFalse(any(c["scope"] == "stage6k" for c in checks.values()))
                self.assertEqual("assembly_ap242" in checks, flags is not None)
                self.assertEqual("ap242_part_pmi" in checks, "part_pmi" in (flags or {}))
                if flags is not None:
                    status = "pass" if "fasteners" in flags else "unverified"
                    self.assertEqual(checks["ap242_fasteners"]["status"], status)

    def test_merged_bolt(self):
        bolt = self.spec["fasteners"][0]["occupied"]
        bolt["head_diameter_mm"] = bolt["shank_diameter_mm"]
        contacts = self.spec["interference"]["contact_allowed"]
        contacts[:] = [c for c in contacts if "bolt" not in c["pair"]]
        _, checks = self.run_case("unverified")
        for key in bolt.keys() - {"kind"}:
            self.assertEqual(checks[f"ap242_fastener_pmi:bolt:{key}"]["status"], "unverified")
        self.assertEqual(checks["ap242_fastener_pmi"]["status"], "unverified")

    def test_invalid(self):
        for flags in ({"fastener_pmi": True}, {"fasteners": True, "fastener_pmi": False},
                      {"fasteners": True, "fastener_pmi": 1}):
            with self.subTest(flags=flags):
                self.spec["ap242"] = flags
                _, checks = self.run_case("fail")
                self.assertTrue(any("fastener_pmi" in c["reason"] for c in checks.values()))
                self.assertFalse(self.step.exists())


if __name__ == "__main__":
    unittest.main()
