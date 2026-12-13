#!/usr/bin/env python3
"""Sumitsubo stage-2 backend probe: build123d parametric L-bracket.

CLI boundary probe: JSON in (file or defaults), JSON only on stdout,
diagnostics on stderr, exit 0 on success / 2 on bad input.
Units: mm.
"""
import argparse
import json
import math
import sys
import time
from pathlib import Path

T_IMPORT_START = time.perf_counter()
from build123d import Box, Cylinder, GeomType, Pos, export_step, export_stl, import_step  # noqa: E402

IMPORT_S = time.perf_counter() - T_IMPORT_START

DEFAULT_PARAMS = {
    "length_mm": 80.0,        # x
    "width_mm": 40.0,         # y
    "base_thickness_mm": 3.0,  # z of base plate
    "wall_thickness_mm": 3.0,  # y thickness of wall (y = width-wall_t .. width)
    "total_height_mm": 30.0,   # z total; wall height = total - base_t = 27
    "hole_diameter_mm": 4.5,
    "hole_centers_xy_mm": [[10, 10], [70, 10], [10, 30], [70, 30]],
}


def log(*args):
    print(*args, file=sys.stderr)


def validate(p):
    for k in ("length_mm", "width_mm", "base_thickness_mm",
              "wall_thickness_mm", "total_height_mm", "hole_diameter_mm"):
        if not isinstance(p.get(k), (int, float)) or p[k] <= 0:
            raise ValueError(f"param {k} must be positive number, got {p.get(k)!r}")
    if p["total_height_mm"] <= p["base_thickness_mm"]:
        raise ValueError("total_height_mm must exceed base_thickness_mm")
    if p["wall_thickness_mm"] >= p["width_mm"]:
        raise ValueError("wall_thickness_mm must be < width_mm")
    for c in p["hole_centers_xy_mm"]:
        if len(c) != 2 or not (0 < c[0] < p["length_mm"]) or not (0 < c[1] < p["width_mm"]):
            raise ValueError(f"hole center out of plate: {c!r}")


def build(p):
    """Algebra API. Box/Cylinder are centered by default."""
    L, W = p["length_mm"], p["width_mm"]
    bt, wt, H = p["base_thickness_mm"], p["wall_thickness_mm"], p["total_height_mm"]
    wall_h = H - bt
    base = Pos(L / 2, W / 2, bt / 2) * Box(L, W, bt)
    wall = Pos(L / 2, W - wt / 2, bt + wall_h / 2) * Box(L, wt, wall_h)
    part = base + wall
    r = p["hole_diameter_mm"] / 2
    for x, y in p["hole_centers_xy_mm"]:
        # cutter overshoots base plate in z only; holes are away from wall in y
        cutter = Pos(x, y, bt / 2) * Cylinder(radius=r, height=bt + 2.0)
        part = part - cutter
    return part


def analytic_volume(p):
    L, W = p["length_mm"], p["width_mm"]
    bt, wt, H = p["base_thickness_mm"], p["wall_thickness_mm"], p["total_height_mm"]
    r = p["hole_diameter_mm"] / 2
    return (L * W * bt + L * wt * (H - bt)
            - len(p["hole_centers_xy_mm"]) * math.pi * r * r * bt)


def vec(v):
    return [round(float(v.X), 6), round(float(v.Y), 6), round(float(v.Z), 6)]


def measure(shape):
    bb = shape.bounding_box()
    cylinders = []
    try:
        from OCP.BRepAdaptor import BRepAdaptor_Surface
    except Exception as e:  # pragma: no cover
        BRepAdaptor_Surface = None
        log(f"OCP adaptor unavailable: {e}")
    faces = shape.faces()
    for f in faces:
        gt = f.geom_type  # property in 0.14.0 (not a method)
        if callable(gt):
            gt = gt()
        if gt != GeomType.CYLINDER:
            continue
        entry = {
            "area_mm2": round(float(f.area), 6),
            "face_center_mm": vec(f.center()),
        }
        # build123d-level radius if present
        for attr in ("radius",):
            try:
                entry[f"face_{attr}"] = float(getattr(f, attr))
            except Exception:
                pass
        if BRepAdaptor_Surface is not None:
            try:
                adaptor = BRepAdaptor_Surface(f.wrapped)
                cyl = adaptor.Cylinder()
                axis = cyl.Axis()
                loc, direction = axis.Location(), axis.Direction()
                entry["ocp_radius_mm"] = round(float(cyl.Radius()), 6)
                entry["ocp_axis_location_mm"] = [round(loc.X(), 6), round(loc.Y(), 6), round(loc.Z(), 6)]
                entry["ocp_axis_direction"] = [round(direction.X(), 6), round(direction.Y(), 6), round(direction.Z(), 6)]
            except Exception as e:
                entry["ocp_error"] = repr(e)
        cylinders.append(entry)
    cylinders.sort(key=lambda e: (e.get("ocp_radius_mm", 0),
                                  e["face_center_mm"][0], e["face_center_mm"][1]))
    # Hole axes from OCP cylinder axis location. NOTE: face.center() is a
    # point ON the cylindrical surface (seam side), not the axis centre.
    holes = sorted({(round(e["ocp_axis_location_mm"][0], 4),
                     round(e["ocp_axis_location_mm"][1], 4),
                     e.get("ocp_radius_mm")) for e in cylinders
                    if "ocp_axis_location_mm" in e})
    return {
        "bbox_min_mm": vec(bb.min),
        "bbox_max_mm": vec(bb.max),
        "bbox_size_mm": vec(bb.size),
        "volume_mm3": round(float(shape.volume), 6),
        "area_mm2": round(float(shape.area), 6),
        "is_valid": bool(shape.is_valid() if callable(shape.is_valid) else shape.is_valid),  # property in 0.14.0
        "face_count": len(faces),
        "solid_count": len(shape.solids()),
        "cylindrical_faces": cylinders,
        "inferred_holes_xy_radius": [list(h) for h in holes],
    }


def run_case(name, params, outdir, write_files=False):
    validate(params)
    t0 = time.perf_counter()
    part = build(params)
    t_gen = time.perf_counter() - t0

    result = {
        "case": name,
        "params": params,
        "analytic_volume_mm3": round(analytic_volume(params), 6),
        "declared_bbox_size_mm": [params["length_mm"], params["width_mm"],
                                  params["total_height_mm"]],
        "timing_s": {"generate": round(t_gen, 6)},
        "generated": measure(part),
    }
    if write_files:
        outdir = Path(outdir)
        outdir.mkdir(parents=True, exist_ok=True)
        step_path = outdir / f"bracket_{name}.step"
        stl_path = outdir / f"bracket_{name}.stl"
        t0 = time.perf_counter(); export_step(part, str(step_path))
        result["timing_s"]["export_step"] = round(time.perf_counter() - t0, 6)
        t0 = time.perf_counter(); export_stl(part, str(stl_path))
        result["timing_s"]["export_stl"] = round(time.perf_counter() - t0, 6)
        t0 = time.perf_counter(); back = import_step(str(step_path))
        result["timing_s"]["import_step"] = round(time.perf_counter() - t0, 6)
        t0 = time.perf_counter(); result["step_readback"] = measure(back)
        result["timing_s"]["measure_readback"] = round(time.perf_counter() - t0, 6)
        result["files"] = {
            "step": {"path": str(step_path), "bytes": step_path.stat().st_size},
            "stl": {"path": str(stl_path), "bytes": stl_path.stat().st_size},
        }
        # readback vs generated deltas
        g, b = result["generated"], result["step_readback"]
        result["readback_delta"] = {
            "bbox_size_mm": [round(b["bbox_size_mm"][i] - g["bbox_size_mm"][i], 9) for i in range(3)],
            "volume_mm3": round(b["volume_mm3"] - g["volume_mm3"], 9),
        }
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--params-json", help="JSON file overriding default params (single case)")
    ap.add_argument("--outdir", default=str(Path(__file__).parent),
                    help="where STEP/STL go")
    ap.add_argument("--suite", action="store_true",
                    help="run base + thickness-change + length-change + mismatch cases")
    args = ap.parse_args(argv)
    try:
        if args.suite:
            base = dict(DEFAULT_PARAMS)
            thick = {**base, "base_thickness_mm": 4.0}
            longer = {**base, "length_mm": 90.0}
            cases = [
                run_case("base", base, args.outdir, write_files=True),
                run_case("thickness4", thick, args.outdir, write_files=True),
                run_case("length90", longer, args.outdir, write_files=True),
            ]
            # mismatch detection: declare 80mm but actual part is the 90mm one
            declared = [80.0, 40.0, 30.0]
            actual = cases[2]["step_readback"]["bbox_size_mm"]
            mismatch = {
                "declared_bbox_size_mm": declared,
                "actual_readback_bbox_size_mm": actual,
                "diff_mm": [round(actual[i] - declared[i], 6) for i in range(3)],
                "detected": any(abs(actual[i] - declared[i]) > 1e-6 for i in range(3)),
            }
            out = {"import_build123d_s": round(IMPORT_S, 6),
                   "cases": cases, "mismatch_check": mismatch}
        else:
            params = dict(DEFAULT_PARAMS)
            if args.params_json:
                params.update(json.loads(Path(args.params_json).read_text()))
            out = {"import_build123d_s": round(IMPORT_S, 6),
                   "cases": [run_case("single", params, args.outdir, write_files=True)]}
    except Exception as e:
        log(f"error: {type(e).__name__}: {e}")
        return 2
    json.dump(out, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
