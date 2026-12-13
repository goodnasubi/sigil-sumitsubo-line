"""段6j。アセンブリ内部品のPMI書き出しと読み戻し照合（AP242）。"""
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


def _write_part(root, filename, part_spec):
    path = root / filename
    data = json.dumps(part_spec, ensure_ascii=False).encode("utf-8")
    path.write_bytes(data)
    return {
        "path": filename,
        "name": part_spec["name"],
        "version": part_spec["version"],
        "sha256": hashlib.sha256(data).hexdigest(),
    }


class AssemblyPartPMI(unittest.TestCase):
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
        self.spec = load_example("assembly_ap242_part_pmi.json")
        for part in self.spec["parts"]:
            shutil.copy(HERE / "examples" / part["spec"]["path"], self.root)
        self.step = self.root / "out/assembly_ap242_part_pmi.step"

    def run_case(self, expected, judged=None, python_bin=BACKEND_PYTHON):
        path = self.root / "assembly.json"
        path.write_text(json.dumps(self.spec, ensure_ascii=False), encoding="utf-8")
        cmd = [sys.executable, str(HERE / "sumitsubo.py"), str(path),
               "--checker", self.checker, "--judge", self.judge,
               "--python", str(python_bin)]
        if judged is not None:
            other = self.root / "judge.json"
            other.write_text(json.dumps(judged, ensure_ascii=False), encoding="utf-8")
            cmd.extend(["--judge-spec", str(other)])
        proc = subprocess.run(cmd, cwd=self.root, capture_output=True, text=True)
        self.assertTrue(proc.stdout, proc.stderr)
        out = json.loads(proc.stdout)
        checks = checks_by_id(out)
        failures = [f"{k}: {c['reason']}" for k, c in checks.items()
                    if c["status"] == "fail"]
        self.assertEqual(out["overall"], expected, failures or proc.stderr)
        self.assertEqual(proc.returncode, int(expected == "fail"))
        return out, checks

    def test_roundtrip(self):
        _, checks = self.run_case("pass")
        header = self.step.read_text(encoding="utf-8", errors="replace").split("ENDSEC;")[0]
        self.assertIn("AP242_MANAGED_MODEL", header)

        # 部品インスタンスごとに宣言寸法・幾何公差・データム・材料・検証特性・項目数が合格
        expected_pass = (
            "assembly_ap242",
            "assembly_roundtrip",
            "ap242_part_pmi",
            "ap242_part_pmi_tolerance_sign",
            # channel (u_channel)
            "ap242_part_pmi:channel:dimension:length",
            "ap242_part_pmi:channel:dimension:bottom_width",
            "ap242_part_pmi:channel:dimension:wall_height",
            "ap242_part_pmi:channel:dimension:thickness",
            "ap242_part_pmi:channel:hole_diameter:mount_holes",
            "ap242_part_pmi:channel:datum:A",
            "ap242_part_pmi:channel:datum:B",
            "ap242_part_pmi:channel:datum:C",
            "ap242_part_pmi:channel:geometric_tolerance:base_flatness",
            "ap242_part_pmi:channel:geometric_tolerance:base_top_parallelism",
            "ap242_part_pmi:channel:geometric_tolerance:wall_a_perpendicularity",
            "ap242_part_pmi:channel:geometric_tolerance:wall_b_perpendicularity",
            "ap242_part_pmi:channel:geometric_tolerance:hole_position",
            "ap242_part_pmi:channel:item_counts",
            "ap242_part_pmi:channel:material",
            "ap242_part_pmi:channel:validation_properties",
            # spacer (spacer, 平行移動+90度回転、同名データムA)
            "ap242_part_pmi:spacer:dimension:outer_diameter",
            "ap242_part_pmi:spacer:dimension:inner_diameter",
            "ap242_part_pmi:spacer:dimension:length",
            "ap242_part_pmi:spacer:hole_diameter:bore",
            "ap242_part_pmi:spacer:datum:A",
            "ap242_part_pmi:spacer:geometric_tolerance:bottom_flatness",
            "ap242_part_pmi:spacer:geometric_tolerance:top_parallelism",
            "ap242_part_pmi:spacer:geometric_tolerance:bore_perpendicularity",
            "ap242_part_pmi:spacer:item_counts",
            "ap242_part_pmi:spacer:material",
            "ap242_part_pmi:spacer:validation_properties",
        )
        for key in expected_pass:
            self.assertIn(key, checks, key)
            self.assertEqual(checks[key]["status"], "pass", f"{key}: {checks[key]}")
            if key.startswith("ap242_part_pmi"):
                self.assertEqual(checks[key]["scope"], "stage6j", key)

        # 未検証範囲の明示（他の読み手・図形PMI・締結部品）
        for key in ("ap242_part_pmi_graphical", "ap242_part_pmi_other_readers",
                    "ap242_reader", "ap242_fasteners", "pmi"):
            self.assertEqual(checks[key]["status"], "unverified", key)
            self.assertEqual(checks[key]["scope"], "optional", key)
        self.assertIn("他の読み手", checks["ap242_part_pmi_other_readers"]["reason"])

    def test_combined_with_fasteners_ap242(self):
        self.spec["ap242"] = {"fasteners": True, "part_pmi": True}
        _, checks = self.run_case("pass")
        for key in ("assembly_ap242", "ap242_fasteners", "ap242_part_pmi",
                    "ap242_fastener_shape:bolt", "ap242_part_pmi:spacer:material"):
            self.assertEqual(checks[key]["status"], "pass", key)

    def test_distinct_materials_and_part_without_pmi_key(self):
        """部品仕様に pmi キーが無く、異なる材料を持っていてもアセンブリ宣言で往復できる。"""
        spacer = load_example("spacer.json")
        spacer.pop("pmi", None)
        spacer["material"] = {"name": "steel_304", "density_g_cm3": 7.93}
        ref = _write_part(self.root, "spacer_steel.json", spacer)
        self.spec["parts"][1]["spec"] = ref
        _, checks = self.run_case("pass")
        self.assertEqual(checks["ap242_part_pmi:spacer:material"]["status"], "pass")
        self.assertEqual(checks["ap242_part_pmi:channel:material"]["status"], "pass")
        self.assertEqual(
            checks["ap242_part_pmi:spacer:material"]["measured"][0]["name"],
            "steel_304")
        self.assertEqual(
            checks["ap242_part_pmi:channel:material"]["measured"][0]["name"],
            "aluminum_5052")

    def test_pmi_value_mismatch(self):
        """PMI の寸法・幾何公差・データム・材料の値をずらすと該当部品の項目が不合格になる。"""
        cases = [
            ("dimension",
             lambda s: s["dimensions"][2].__setitem__("nominal_mm", 15.5),
             "ap242_part_pmi:spacer:dimension:length"),
            ("geometric_tolerance",
             lambda s: s["geometric_tolerances"][0].__setitem__("value_mm", 0.08),
             "ap242_part_pmi:spacer:geometric_tolerance:bottom_flatness"),
            ("datum",
             lambda s: (s["datums"][0].__setitem__("id", "Z"),
                        s["geometric_tolerances"][1].__setitem__("datums", ["Z"]),
                        s["geometric_tolerances"][2].__setitem__("datums", ["Z"])),
             "ap242_part_pmi:spacer:datum:Z"),
            ("material_name",
             lambda s: s["material"].__setitem__("name", "steel_304"),
             "ap242_part_pmi:spacer:material"),
            ("material_density",
             lambda s: s["material"].__setitem__("density_g_cm3", 7.93),
             "ap242_part_pmi:spacer:material"),
        ]
        for label, mutate, failed_key in cases:
            with self.subTest(label=label):
                judged_spacer = load_example("spacer.json")
                mutate(judged_spacer)
                ref = _write_part(self.root, f"spacer_mut_{label}.json", judged_spacer)
                judged = copy.deepcopy(self.spec)
                judged["parts"][1]["spec"]["path"] = ref["path"]
                _, checks = self.run_case("fail", judged)
                self.assertEqual(checks[failed_key]["status"], "fail", failed_key)
                self.assertEqual(checks["ap242_part_pmi"]["status"], "fail")
                # 相手部品の PMI は影響を受けない
                self.assertEqual(checks["ap242_part_pmi:channel:datum:A"]["status"], "pass")
                self.assertEqual(checks["ap242_part_pmi:channel:material"]["status"], "pass")

    def test_pmi_missing_item_from_readback(self):
        """読み戻しで部品のPMI項目が欠落した場合に不合格になる。"""
        wrapper = self.root / "drop_pmi_python"
        wrapper.write_text(f"""#!/bin/sh
exec {BACKEND_PYTHON} -c '
import importlib.util, sys
spec = importlib.util.spec_from_file_location("worker", sys.argv[1])
w = importlib.util.module_from_spec(spec)
sys.modules["worker"] = w
spec.loader.exec_module(w)
orig = w.read_assembly_part_pmi
def dropped(path, part_params):
    res = orig(path, part_params)
    for p in res["parts"]:
        if p["instance"] == "spacer":
            p["dimensions"] = p["dimensions"][:-1]
            p["datums"] = []
    return res
w.read_assembly_part_pmi = dropped
sys.exit(w.main(sys.argv[2:]))
' "$@"
""", encoding="utf-8")
        wrapper.chmod(0o755)
        _, checks = self.run_case("fail", python_bin=wrapper)
        self.assertEqual(checks["ap242_part_pmi:spacer:datum:A"]["status"], "fail")
        self.assertEqual(checks["ap242_part_pmi:spacer:item_counts"]["status"], "fail")
        self.assertEqual(checks["ap242_part_pmi"]["status"], "fail")
        self.assertEqual(checks["ap242_part_pmi:channel:item_counts"]["status"], "pass")

    def test_legacy_declarations_unchanged(self):
        """宣言なし・段6c・段6e のアセンブリは従来どおりで段6jの項目を出さない。"""
        for label, ap242_val in (("ap214", None), ("stage6c", {}), ("stage6e", {"fasteners": True})):
            with self.subTest(label=label):
                self.spec = load_example("assembly_ap242_part_pmi.json")
                if ap242_val is None:
                    del self.spec["ap242"]
                else:
                    self.spec["ap242"] = ap242_val
                _, checks = self.run_case("pass")
                self.assertFalse(any(k.startswith("ap242_part_pmi") for k in checks))
                self.assertEqual(checks["pmi"]["status"], "unverified")
                if ap242_val is None:
                    self.assertIn("10303 214", self.step.read_text().split("ENDSEC;")[0])

    def test_ap214_cannot_satisfy_part_pmi(self):
        judged = copy.deepcopy(self.spec)
        del self.spec["ap242"]
        _, checks = self.run_case("fail", judged)
        self.assertEqual(checks["assembly_ap242"]["status"], "fail")
        self.assertEqual(checks["ap242_part_pmi"]["status"], "fail")

    def test_unwritten_items_marked_unverified(self):
        """注記自由文・図形PMI要求・密度未宣言材料は未検証と明示され合格と偽らない。"""
        cases = [
            ("notes",
             lambda s: s.__setitem__("pmi", {"notes": ["エッジはバリ取りのこと"]}),
             "ap242_part_pmi:spacer:notes"),
            ("graphical",
             lambda s: s.__setitem__("pmi", {"graphical": True}),
             "ap242_part_pmi:spacer:graphical"),
            ("no_density",
             lambda s: s["material"].pop("density_g_cm3", None),
             "ap242_part_pmi:spacer:material"),
        ]
        for label, mutate, unverified_key in cases:
            with self.subTest(label=label):
                spacer = load_example("spacer.json")
                mutate(spacer)
                ref = _write_part(self.root, f"spacer_{label}.json", spacer)
                self.spec = load_example("assembly_ap242_part_pmi.json")
                self.spec["parts"][1]["spec"] = ref
                _, checks = self.run_case("unverified")
                self.assertEqual(checks[unverified_key]["status"], "unverified", unverified_key)
                self.assertEqual(checks[unverified_key]["scope"], "stage6j", unverified_key)
                self.assertEqual(checks["ap242_part_pmi"]["status"], "unverified")
                self.assertEqual(checks["ap242_part_pmi"]["scope"], "stage6j")

    def test_theoretical_angle_and_feature_marked_unverified(self):
        """傾斜度の理論角度・輪郭度の理論形状参照は未検証として明示される。"""
        flange_ang = load_example("round_flange_orientation_runout.json")
        flange_prof = load_example("round_flange_profile.json")
        ref_ang = _write_part(self.root, "flange_ang.json", flange_ang)
        ref_prof = _write_part(self.root, "flange_prof.json", flange_prof)
        self.spec = {
            "schema": "sumitsubo-assembly-v1",
            "name": "assembly_ap242_part_pmi",
            "ap242": {"part_pmi": True},
            "version": "0.1.0",
            "units": {"length": "mm", "angle": "deg"},
            "parts": [
                {
                    "instance": "flange_ang",
                    "spec": ref_ang,
                    "placement": {"translation_mm": [0, 0, 0],
                                  "rotation": {"axis": [0, 0, 1], "angle_deg": 0}},
                },
                {
                    "instance": "flange_prof",
                    "spec": ref_prof,
                    "placement": {"translation_mm": [200, 0, 0],
                                  "rotation": {"axis": [0, 0, 1], "angle_deg": 0}},
                },
            ],
            "interference": {"min_gap_mm": 1.0},
            "constraints": [],
            "effects": {
                "reads": ["spec", "parts"],
                "writes": [{"format": "step", "dir": "out/"}],
                "network": "none",
                "machine_send": False,
            },
        }
        _, checks = self.run_case("pass")
        self.assertEqual(checks["ap242_part_pmi"]["status"], "pass")
        ang_keys = [k for k in checks if k.startswith("ap242_part_pmi:flange_ang:theoretical_angle:")]
        prof_keys = [k for k in checks if k.startswith("ap242_part_pmi:flange_prof:theoretical_feature:")]
        self.assertTrue(ang_keys, checks.keys())
        self.assertTrue(prof_keys, checks.keys())
        for k in ang_keys + prof_keys:
            self.assertEqual(checks[k]["status"], "unverified", k)
            self.assertEqual(checks[k]["scope"], "optional", k)

    def test_invalid_declarations(self):
        for value in (False, "true", 1, None, {"part_pmi": True, "unknown": 1}):
            with self.subTest(value=value):
                self.spec = load_example("assembly_ap242_part_pmi.json")
                self.spec["ap242"] = value if isinstance(value, dict) else {"part_pmi": value}
                _, checks = self.run_case("fail")
                self.assertTrue(any(c["status"] == "fail" and "ap242" in c["reason"]
                                    for c in checks.values()), checks)
                self.assertFalse(self.step.exists())


if __name__ == "__main__":
    unittest.main()
