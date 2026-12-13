#!/usr/bin/env python3
"""Sumitsubo 段2 幾何ワーカー（build123d、別プロセス境界）。

生成と測定だけを行い、合否判定はしない（判定は judge.sigil。ADR 0001 決定4）。
標準出力は JSON のみ、診断は標準エラー。終了コードは成功時0、失敗時2。
失敗時も標準出力へ {"ok": false, "error": ...} を出す。

使い方:
  worker.py generate --request <要求JSONファイル>
  worker.py measure  --step <STEPファイル>

生成要求 JSON:
  {
    "params": {
      "length_mm": 80, "width_mm": 40, "height_mm": 30,
      "thickness_mm": 3.0,
      "holes": [{"centers_mm": [[10,10], ...], "diameter_mm": 4.5}]
    },
    "outputs": [{"format": "step", "path": "out/part.step"},
                {"format": "stl",  "path": "out/part.stl"}]
  }

形状: 板金 L 字ブラケット。原点は底面フランジの角、x=長さ、y=幅、z=高さ。
底板は [0,length]x[0,width]x[0,thickness]、壁は y=[width-thickness,width]、
z=[thickness,height]。穴は底板を z 方向に貫通する。曲げ部は鋭角
（曲げ R は付けない。曲げ半径の照合は未検証として judge 側で明示する）。

測定値の取り出し方:
- 外形: bounding box の min/max/size。
- 体積・表面積・面数・ソリッド数・妥当性: 形状のプロパティ。
- 円筒面: OCP の BRepAdaptor_Surface(...).Cylinder() から半径と軸
  （軸位置・軸方向）を取る。面中心は円筒面上の点であり穴中心ではない。
  同一軸・同一半径の面は holes へ1件に束ね、軸位置を z=0 平面へ射影して
  穴中心とする（軸が z 方向でない場合は射影せず軸位置そのまま）。
- 板厚: 軸平行な平面（法線が ±x/±y/±z）のオフセットを軸ごとに集める。
  底板の板厚は z オフセットの最小値とその次の間隔（z=0 と z=thickness）、
  壁の板厚は y オフセットの最大値とその手前の間隔
  （y=width-thickness と y=width）として面を特定して取り出す。
  全間隔の最小値を取ると、高さが板厚の2倍未満の場合に壁の残り高さを
  板厚と誤認するため、その方法は使わない。
  平面オフセット一覧もそのまま返すので、取り出し方は検証可能である。
"""
import argparse
import ctypes
import json
import os
import sys
from pathlib import Path


def quiet(fn, *args):
    """OCCT が標準出力へ診断を出すことがあるため、幾何操作中は標準エラーへ逃がす。

    標準出力は JSON のみという境界を守るためである。
    """
    sys.stdout.flush()
    saved = os.dup(1)
    try:
        os.dup2(2, 1)
        result = fn(*args)
        # OCCT の診断は C の標準出力バッファに溜まり、終了時にまとめて
        # 出ることがある。fd を戻す前に流し切る。
        try:
            ctypes.CDLL(None).fflush(None)
        except Exception:
            pass
        return result
    finally:
        sys.stdout.flush()
        os.dup2(saved, 1)
        os.close(saved)


def log(*args):
    print(*args, file=sys.stderr)


def fail(message):
    json.dump({"ok": False, "error": str(message)}, sys.stdout, ensure_ascii=False)
    sys.stdout.write("\n")
    return 2


def validate_params(p):
    for k in ("length_mm", "width_mm", "height_mm", "thickness_mm"):
        v = p.get(k)
        if not isinstance(v, (int, float)) or isinstance(v, bool) or v <= 0:
            raise ValueError(f"params.{k} は正の数値が必要: {v!r}")
    if p["height_mm"] <= p["thickness_mm"]:
        raise ValueError("height_mm は thickness_mm より大きい必要がある")
    if p["thickness_mm"] >= p["width_mm"]:
        raise ValueError("thickness_mm は width_mm 未満が必要")
    holes = p.get("holes", [])
    if not isinstance(holes, list):
        raise ValueError("params.holes は一覧が必要")
    for h in holes:
        d = h.get("diameter_mm")
        if not isinstance(d, (int, float)) or isinstance(d, bool) or d <= 0:
            raise ValueError(f"holes.diameter_mm は正の数値が必要: {d!r}")
        r = d / 2.0
        for c in h.get("centers_mm", []):
            if len(c) != 2:
                raise ValueError(f"穴中心は [x, y] が必要: {c!r}")
            x, y = c
            if not (r <= x <= p["length_mm"] - r and r <= y <= p["width_mm"] - r):
                raise ValueError(f"穴が底板からはみ出す: center={c!r} diameter={d!r}")
            if y + r > p["width_mm"] - p["thickness_mm"]:
                raise ValueError(f"穴が壁と重なる: center={c!r} diameter={d!r}")


def build(p):
    from build123d import Box, Cylinder, Pos

    length, width = p["length_mm"], p["width_mm"]
    height, t = p["height_mm"], p["thickness_mm"]
    wall_h = height - t
    base = Pos(length / 2, width / 2, t / 2) * Box(length, width, t)
    wall = Pos(length / 2, width - t / 2, t + wall_h / 2) * Box(length, t, wall_h)
    part = base + wall
    for h in p.get("holes", []):
        r = h["diameter_mm"] / 2.0
        for x, y in h.get("centers_mm", []):
            cutter = Pos(x, y, t / 2) * Cylinder(radius=r, height=t + 2.0)
            part = part - cutter
    return part


def _vec(v):
    return [round(float(v.X), 6), round(float(v.Y), 6), round(float(v.Z), 6)]


def measure(shape):
    from build123d import GeomType
    from OCP.BRepAdaptor import BRepAdaptor_Surface

    bb = shape.bounding_box()
    cylinders = []
    plane_offsets = {"x": set(), "y": set(), "z": set()}
    faces = shape.faces()
    for f in faces:
        gt = f.geom_type
        if callable(gt):
            gt = gt()
        if gt == GeomType.CYLINDER:
            adaptor = BRepAdaptor_Surface(f.wrapped)
            cyl = adaptor.Cylinder()
            axis = cyl.Axis()
            loc, direction = axis.Location(), axis.Direction()
            cylinders.append({
                "radius_mm": round(float(cyl.Radius()), 6),
                "axis_location_mm": [round(loc.X(), 6), round(loc.Y(), 6), round(loc.Z(), 6)],
                "axis_direction": [round(direction.X(), 6), round(direction.Y(), 6),
                                   round(direction.Z(), 6)],
                "area_mm2": round(float(f.area), 6),
            })
        elif gt == GeomType.PLANE:
            # 法線は面中心での法線。軸平行な面だけオフセットを集める。
            try:
                n = f.normal_at()
            except Exception:
                continue
            center = f.center()
            comps = [abs(n.X), abs(n.Y), abs(n.Z)]
            axis_i = comps.index(max(comps))
            if comps[axis_i] < 0.999999:
                continue
            offset = [center.X, center.Y, center.Z][axis_i]
            plane_offsets["xyz"[axis_i]].add(round(float(offset), 6))

    offsets = {k: sorted(v) for k, v in plane_offsets.items()}
    # 板厚: 底板は z 最小オフセットとその次、壁は y 最大オフセットと
    # その手前の間隔として面を特定する（docstring 参照）。
    z_vals, y_vals = offsets["z"], offsets["y"]
    thickness = round(z_vals[1] - z_vals[0], 6) if len(z_vals) >= 2 else None
    wall_thickness = round(y_vals[-1] - y_vals[-2], 6) if len(y_vals) >= 2 else None

    # 穴: 同一軸（z=0 平面への射影中心）・同一半径で束ねる。
    holes = {}
    for c in cylinders:
        loc = c["axis_location_mm"]
        d = c["axis_direction"]
        if abs(d[2]) > 0.999999:
            # 軸位置は軸上の任意点。z=0 平面へ射影して中心を正規化する。
            s = -loc[2] / d[2]
            cx, cy = loc[0] + s * d[0], loc[1] + s * d[1]
        else:
            cx, cy = loc[0], loc[1]
        key = (round(cx, 4), round(cy, 4), c["radius_mm"])
        holes[key] = {
            "center_mm": [round(cx, 6), round(cy, 6)],
            "diameter_mm": round(c["radius_mm"] * 2.0, 6),
            "axis_direction": d,
        }

    is_valid = shape.is_valid
    if callable(is_valid):
        is_valid = is_valid()
    return {
        "bbox_min_mm": _vec(bb.min),
        "bbox_max_mm": _vec(bb.max),
        "bbox_size_mm": _vec(bb.size),
        "volume_mm3": round(float(shape.volume), 6),
        "area_mm2": round(float(shape.area), 6),
        "face_count": len(faces),
        "solid_count": len(shape.solids()),
        "is_valid": bool(is_valid),
        "thickness_mm": thickness,
        "wall_thickness_mm": wall_thickness,
        "plane_offsets_mm": offsets,
        "cylindrical_faces": cylinders,
        "holes": sorted(holes.values(), key=lambda h: (h["center_mm"][0], h["center_mm"][1])),
    }


def cmd_generate(request_path):
    req = json.loads(Path(request_path).read_text(encoding="utf-8"))
    params = req["params"]
    outputs = req.get("outputs", [])
    validate_params(params)
    for o in outputs:
        if o.get("format") not in ("step", "stl"):
            raise ValueError(f"未対応の書き出し形式: {o.get('format')!r}")
        if not o.get("path"):
            raise ValueError("outputs.path が必要")

    from build123d import export_step, export_stl, import_step

    part = quiet(build, params)
    result = {
        "ok": True,
        "mode": "generate",
        "generated": quiet(measure, part),
        "files": [],
        "readback": None,
        "readback_error": None,
    }
    step_path = None
    for o in outputs:
        path = Path(o["path"])
        path.parent.mkdir(parents=True, exist_ok=True)
        if o["format"] == "step":
            quiet(export_step, part, str(path))
            step_path = path
        else:
            quiet(export_stl, part, str(path))
        result["files"].append({
            "format": o["format"],
            "path": str(path),
            "bytes": path.stat().st_size,
        })
    if step_path is not None:
        try:
            back = quiet(import_step, str(step_path))
            measured = quiet(measure, back)
            # 壊れた STEP は例外にならず空形状で返ることがある（実測）。
            if measured["solid_count"] == 0 or measured["face_count"] == 0:
                result["readback_error"] = "STEP読み戻しで形状が得られなかった（空形状）"
            else:
                result["readback"] = measured
        except Exception as e:
            result["readback_error"] = f"{type(e).__name__}: {e}"
    json.dump(result, sys.stdout, ensure_ascii=False)
    sys.stdout.write("\n")
    return 0


def cmd_measure(step_path):
    from build123d import import_step

    try:
        shape = quiet(import_step, str(step_path))
        measured = quiet(measure, shape)
        # 壊れた STEP は例外にならず空形状で返ることがある（実測）。
        if measured["solid_count"] == 0 or measured["face_count"] == 0:
            return fail("STEP読み戻し失敗: 形状が得られなかった（空形状）")
    except Exception as e:
        return fail(f"STEP読み戻し失敗: {type(e).__name__}: {e}")
    json.dump({
        "ok": True,
        "mode": "measure",
        "generated": None,
        "files": [],
        "readback": measured,
        "readback_error": None,
    }, sys.stdout, ensure_ascii=False)
    sys.stdout.write("\n")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="mode", required=True)
    gen = sub.add_parser("generate")
    gen.add_argument("--request", required=True)
    mea = sub.add_parser("measure")
    mea.add_argument("--step", required=True)
    args = ap.parse_args(argv)
    try:
        if args.mode == "generate":
            return cmd_generate(args.request)
        return cmd_measure(args.step)
    except Exception as e:
        log(f"error: {type(e).__name__}: {e}")
        return fail(f"{type(e).__name__}: {e}")


if __name__ == "__main__":
    sys.exit(main())
