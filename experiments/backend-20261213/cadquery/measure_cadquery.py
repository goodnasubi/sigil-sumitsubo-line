#!/usr/bin/env python3
"""Sumitsubo stage2 backend measurement: CadQuery headless.
CLI boundary test: reads JSON params from stdin (or --params file / defaults),
writes ONLY JSON to stdout, diagnostics to stderr, exit 0 on success.
Usage:
  python measure_cadquery.py [--outdir DIR] [--params JSON] [--declared-length MM]
"""
import argparse, json, math, os, sys, time, traceback
from pathlib import Path

def log(*a): print(*a, file=sys.stderr, flush=True)

def build(cq, p):
    L=p["length"]; W=p["width"]; H=p["height"]; t=p["thickness"]
    # base: L x W x t at origin corner; wall: L x t x (H-t), y=W-t..W, z=t..H
    base = cq.Workplane("XY").box(L, W, t, centered=(False, False, False))
    wall = (cq.Workplane("XY").workplane(offset=t)
            .center(L/2, W - t/2).box(L, t, H - t, centered=(True, True, False)))
    solid = base.union(wall)
    # holes through base plate only (z 0..t, cut slightly beyond)
    r = p["hole_diameter"]/2.0
    for (hx, hy) in p["holes"]:
        cutter = (cq.Workplane("XY").workplane(offset=-1)
                  .center(hx, hy).circle(r).extrude(t + 2))
        solid = solid.cut(cutter)
    return solid

def measure_shape(shape):
    """shape: cadquery Shape/Compound/Solid"""
    bb = shape.BoundingBox()
    vol = shape.Volume()
    # faces / cylindrical faces via OCP
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_SurfaceType
    cyl=[]
    faces = shape.Faces()
    for f in faces:
        try:
            ad = BRepAdaptor_Surface(f.wrapped)
            if ad.GetType() == GeomAbs_SurfaceType.GeomAbs_Cylinder:
                cyl_surf = ad.Cylinder()
                ax = cyl_surf.Axis()
                loc = ax.Location(); d = ax.Direction()
                # face center of mass for a point on/near axis reference
                c = f.Center()
                cyl.append({
                    "radius_mm": cyl_surf.Radius(),
                    "axis_location_mm": [loc.X(), loc.Y(), loc.Z()],
                    "axis_direction": [d.X(), d.Y(), d.Z()],
                    "face_center_mm": [c.x, c.y, c.z],
                    "face_area_mm2": f.Area(),
                })
        except Exception as e:
            cyl.append({"error": str(e)})
    # dedupe/sort cylinders by radius+axis location rounded
    cyl_sorted = sorted([c for c in cyl if "radius_mm" in c],
                        key=lambda c:(round(c["radius_mm"],6),
                                      [round(v,4) for v in c["axis_location_mm"]],
                                      [round(v,4) for v in c["face_center_mm"]]))
    return {
        "bbox_mm": {"xmin":bb.xmin,"xmax":bb.xmax,"ymin":bb.ymin,"ymax":bb.ymax,
                    "zmin":bb.zmin,"zmax":bb.zmax,
                    "dx":bb.xmax-bb.xmin,"dy":bb.ymax-bb.ymin,"dz":bb.zmax-bb.zmin},
        "volume_mm3": vol,
        "face_count": len(faces),
        "cylindrical_faces": cyl_sorted,
    }

def expected(p):
    L,W,H,t=p["length"],p["width"],p["height"],p["thickness"]
    vol = L*W*t + L*t*(H-t) - len(p["holes"])*math.pi*(p["hole_diameter"]/2)**2*t
    return {"bbox_dx":L,"bbox_dy":W,"bbox_dz":H,"volume_mm3":vol}

def run_case(cq, name, params, outdir, declared=None):
    t0=time.perf_counter(); wp=build(cq, params); t_build=time.perf_counter()-t0
    shape = wp.val()
    t0=time.perf_counter(); m=measure_shape(shape); t_measure=time.perf_counter()-t0
    step_path = outdir/f"{name}.step"; stl_path = outdir/f"{name}.stl"
    t0=time.perf_counter(); cq.exporters.export(wp, str(step_path)); t_step=time.perf_counter()-t0
    t0=time.perf_counter(); cq.exporters.export(wp, str(stl_path)); t_stl=time.perf_counter()-t0
    # STEP readback
    t0=time.perf_counter()
    imported = cq.importers.importStep(str(step_path))
    imp_shape = imported.val()
    # importStep may return compound; measure as-is
    m2 = measure_shape(imp_shape)
    t_read=time.perf_counter()-t0
    exp = expected(params)
    result={
        "name":name,"params":params,"expected":exp,
        "generated":m,"step_readback":m2,
        "files":{"step":{"path":str(step_path),"bytes":step_path.stat().st_size},
                 "stl":{"path":str(stl_path),"bytes":stl_path.stat().st_size}},
        "timing_s":{"build":t_build,"measure_generated":t_measure,
                    "export_step":t_step,"export_stl":t_stl,"import_step_and_measure":t_read},
        "checks":{
            "bbox_dx_err_mm": m2["bbox_mm"]["dx"]-exp["bbox_dx"],
            "bbox_dy_err_mm": m2["bbox_mm"]["dy"]-exp["bbox_dy"],
            "bbox_dz_err_mm": m2["bbox_mm"]["dz"]-exp["bbox_dz"],
            "volume_err_mm3": m2["volume_mm3"]-exp["volume_mm3"],
            "volume_rel_err": (m2["volume_mm3"]-exp["volume_mm3"])/exp["volume_mm3"],
        },
    }
    if declared is not None:
        result["declared_vs_measured"]={
            "declared_length_mm": declared,
            "measured_length_mm": m2["bbox_mm"]["dx"],
            "diff_mm": m2["bbox_mm"]["dx"]-declared,
            "detected_mismatch_abs_gt_0.01mm": abs(m2["bbox_mm"]["dx"]-declared)>0.01,
        }
    return result

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--outdir", default=str(Path(__file__).parent))
    ap.add_argument("--params", default=None, help="JSON string; if omitted and stdin is piped JSON with 'length', use as single case")
    args=ap.parse_args()
    outdir=Path(args.outdir); outdir.mkdir(parents=True, exist_ok=True)
    t_import0=time.perf_counter()
    import cadquery as cq
    t_import=time.perf_counter()-t_import0
    log(f"cadquery imported in {t_import:.3f}s")
    base_params={"length":80.0,"width":40.0,"height":30.0,"thickness":3.0,
                 "hole_diameter":4.5,"holes":[[10,10],[70,10],[10,30],[70,30]]}
    # single-case stdin mode (CLI boundary probe)
    stdin_data=""
    if args.params:
        stdin_data=args.params
    elif not sys.stdin.isatty():
        # only read if data available without blocking in interactive use:
        # caller pipes JSON; in measurement run we pass --params or /dev/null
        stdin_data=sys.stdin.read().strip()
    if stdin_data:
        p=dict(base_params); p.update(json.loads(stdin_data))
        declared=p.pop("declared_length", None)
        case=run_case(cq,"cli_single",p,outdir,declared=declared)
        print(json.dumps({"ok":True,"import_s":t_import,"case":case},ensure_ascii=False))
        return 0
    cases=[]
    cases.append(run_case(cq,"bracket_base",base_params,outdir,declared=80.0))
    # param change 1: thickness 3->4 (height stays 30, wall z=4..30, holes through 4mm)
    p2=dict(base_params); p2["thickness"]=4.0
    cases.append(run_case(cq,"bracket_t4",p2,outdir))
    # param change 2: length 80->90, holes x 70->80 to keep symmetric inset 10
    p3=dict(base_params); p3["length"]=90.0; p3["holes"]=[[10,10],[80,10],[10,30],[80,30]]
    # declared mismatch probe: declare 80 while actual 90
    cases.append(run_case(cq,"bracket_L90_declared80",p3,outdir,declared=80.0))
    out={"ok":True,"import_cadquery_s":t_import,"cases":cases}
    print(json.dumps(out,ensure_ascii=False,indent=2))
    return 0

if __name__=="__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc(file=sys.stderr)
        print(json.dumps({"ok":False,"error":"see stderr"}))
        sys.exit(1)
