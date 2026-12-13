#!/usr/bin/env python3
"""Sumitsubo 段2・段3 幾何ワーカー（build123d、別プロセス境界）。

生成と測定だけを行い、合否判定はしない（判定は judge.sigil。ADR 0001 決定4）。
標準出力は JSON のみ、診断は標準エラー。終了コードは成功時0、失敗時2。
失敗時も標準出力へ {"ok": false, "error": ...} を出す。

使い方:
  worker.py generate --request <要求JSONファイル>
  worker.py measure  --step <STEPファイル> [--keepout-box <JSON>]

生成要求 JSON:
  {
    "params": {
      "part_type": "l_bracket" | "flat_panel",
      "length_mm": 80, "width_mm": 40, "height_mm": 30,
      "thickness_mm": 3.0, "bend_radius_mm": 3.0, "k_factor": 0.5,
      "holes": [{"centers_mm": [[10,10], ...], "diameter_mm": 4.5}],
      "keepout_box_mm": {"min_mm": [0,0,10], "max_mm": [80,30,30]}
    },
    "outputs": [{"format": "step", "path": "out/part.step"},
                {"format": "stl",  "path": "out/part.stl"},
                {"format": "dxf",  "path": "out/part.dxf"}]
  }

形状: part_type で切り替える（段5a）。
- l_bracket: 板金 L 字ブラケット。原点は底面フランジの角、x=長さ、y=幅、z=高さ。
- flat_panel: 板金平板パネル（曲げなし）。原点は板の角、x=length、y=width、
  z=板厚。height_mm は使わず、DXF輪郭は length x width そのままで曲げ線は無い。
底板は [0,length]x[0,width]x[0,thickness]、壁は y=[width-thickness,width]、
z=[thickness,height]。穴は底板を z 方向に貫通する。bend_radius_mm が
正の場合は内側角にその半径のフィレット（曲げ R）を付ける。曲げ R が
脚長（width-thickness、height-thickness）に収まらない場合や穴が曲げ
接線域と重なる場合はフィレットを付けず、その理由を測定結果の
bend_note に残す（judge 側で曲げ半径検査が不合格になる）。

keepout_box_mm が与えられた場合は、生成物とその箱との交差体積と
最小距離を測定する（干渉・最小すきまの判定は judge 側）。

DXF は板金展開輪郭である。展開幅は曲げ代の近似式
  展開幅 = width + height - 2*(R+t) + (pi/2)*(R+K*t)   （R>0）
  展開幅 = width + height - t                          （R=0、鋭角）
で求める（K は中立軸の位置係数で、params.k_factor として駆動部から渡す。
段5bでは材料カタログの表と明示宣言が一致した場合にカタログ値が渡り、
非カタログ参照仕様では従来近似 K=0.5 が渡る。K の値の妥当性は
生成モデルでは確かめられず未検証である。k_factor が null の場合は
K が解決できていないため DXF を書き出さない）。
輪郭は長さ length × 展開幅の矩形、穴は底板側の宣言中心の円、
曲げ線は接線位置の直線として書き出し、書き出した DXF を読み戻して
輪郭寸法と穴中心・半径を測定する。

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
import math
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
    part_type = p.get("part_type", "l_bracket")
    if part_type not in ("l_bracket", "flat_panel"):
        raise ValueError(f"params.part_type が未知の部品型: {part_type!r}")
    keys = ("length_mm", "width_mm", "thickness_mm")
    if part_type == "l_bracket":
        keys = keys + ("height_mm",)
    for k in keys:
        v = p.get(k)
        if not isinstance(v, (int, float)) or isinstance(v, bool) or v <= 0:
            raise ValueError(f"params.{k} は正の数値が必要: {v!r}")
    if part_type == "l_bracket":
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
            if part_type == "l_bracket" and y + r > p["width_mm"] - p["thickness_mm"]:
                raise ValueError(f"穴が壁と重なる: center={c!r} diameter={d!r}")
    bend_r = p.get("bend_radius_mm", 0)
    if not isinstance(bend_r, (int, float)) or isinstance(bend_r, bool) or bend_r < 0:
        raise ValueError(f"params.bend_radius_mm は非負の数値が必要: {bend_r!r}")
    if part_type == "flat_panel" and bend_r > 0:
        raise ValueError("flat_panel（曲げなし）に bend_radius_mm は指定できない")
    k_factor = p.get("k_factor", 0.5)
    if k_factor is not None and (not isinstance(k_factor, (int, float))
                                 or isinstance(k_factor, bool)
                                 or not 0 < k_factor < 1):
        raise ValueError(f"params.k_factor は 0 より大きく 1 より小さい数値か null が必要: {k_factor!r}")
    keepout = p.get("keepout_box_mm")
    if keepout is not None:
        validate_keepout_box(keepout)


def validate_keepout_box(box):
    if not isinstance(box, dict):
        raise ValueError(f"keepout_box_mm はオブジェクトが必要: {box!r}")
    for key in ("min_mm", "max_mm"):
        v = box.get(key)
        if (not isinstance(v, list) or len(v) != 3
                or any(not isinstance(x, (int, float)) or isinstance(x, bool) for x in v)):
            raise ValueError(f"keepout_box_mm.{key} は数値3要素が必要: {v!r}")
    if any(box["min_mm"][i] >= box["max_mm"][i] for i in range(3)):
        raise ValueError(f"keepout_box_mm は min < max が必要: {box!r}")


def bend_note(p):
    """曲げ R を付けられない理由。付けられる場合は None。"""
    if p.get("part_type", "l_bracket") == "flat_panel":
        return None
    r = p.get("bend_radius_mm", 0) or 0
    if r <= 0:
        return None
    width, height, t = p["width_mm"], p["height_mm"], p["thickness_mm"]
    if r > width - t or r > height - t:
        return (f"曲げ半径 {r}mm が脚長（幅側 {width - t}mm、高さ側 "
                f"{height - t}mm）に収まらないため曲げRを付けていない")
    for h in p.get("holes", []):
        hr = h["diameter_mm"] / 2.0
        for x, y in h.get("centers_mm", []):
            if y + hr > width - t - r:
                return (f"穴中心 ({x}, {y}) が曲げ接線域と重なるため"
                        "曲げRを付けていない")
    return None


def build(p):
    from build123d import Box, Cylinder, Pos, fillet

    length, width = p["length_mm"], p["width_mm"]
    t = p["thickness_mm"]
    if p.get("part_type", "l_bracket") == "flat_panel":
        part = Pos(length / 2, width / 2, t / 2) * Box(length, width, t)
    else:
        height = p["height_mm"]
        wall_h = height - t
        base = Pos(length / 2, width / 2, t / 2) * Box(length, width, t)
        wall = Pos(length / 2, width - t / 2, t + wall_h / 2) * Box(length, t, wall_h)
        part = base + wall
    r = p.get("bend_radius_mm", 0) or 0
    if r > 0 and bend_note(p) is None:
        # 内側角の辺（y=width-t、z=t、x方向の長辺）にフィレットを付ける。
        inner = [e for e in part.edges()
                 if abs(e.center().Y - (width - t)) < 1e-6
                 and abs(e.center().Z - t) < 1e-6
                 and e.length > length - 1.0]
        if len(inner) != 1:
            raise ValueError(f"曲げ内側角の辺が特定できない: {len(inner)}件")
        part = fillet(inner, radius=r)
    for h in p.get("holes", []):
        hr = h["diameter_mm"] / 2.0
        for x, y in h.get("centers_mm", []):
            cutter = Pos(x, y, t / 2) * Cylinder(radius=hr, height=t + 2.0)
            part = part - cutter
    return part


def _vec(v):
    return [round(float(v.X), 6), round(float(v.Y), 6), round(float(v.Z), 6)]


def measure(shape, keepout_box=None):
    from build123d import Box, GeomType, Pos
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

    # 穴: 軸が z 方向の円筒面だけを、同一軸（z=0 平面への射影中心）・
    # 同一半径で束ねる。軸が x 方向の円筒面は曲げ R として分ける。
    holes = {}
    bend_radii = []
    for c in cylinders:
        loc = c["axis_location_mm"]
        d = c["axis_direction"]
        if abs(d[0]) > 0.999999:
            bend_radii.append(c["radius_mm"])
            continue
        if abs(d[2]) <= 0.999999:
            continue
        # 軸位置は軸上の任意点。z=0 平面へ射影して中心を正規化する。
        s = -loc[2] / d[2]
        cx, cy = loc[0] + s * d[0], loc[1] + s * d[1]
        key = (round(cx, 4), round(cy, 4), c["radius_mm"])
        holes[key] = {
            "center_mm": [round(cx, 6), round(cy, 6)],
            "diameter_mm": round(c["radius_mm"] * 2.0, 6),
            "axis_direction": d,
        }

    is_valid = shape.is_valid
    if callable(is_valid):
        is_valid = is_valid()

    keepout = None
    if keepout_box is not None:
        validate_keepout_box(keepout_box)
        lo, hi = keepout_box["min_mm"], keepout_box["max_mm"]
        size = [hi[i] - lo[i] for i in range(3)]
        box = Pos(lo[0] + size[0] / 2, lo[1] + size[1] / 2,
                  lo[2] + size[2] / 2) * Box(*size)
        inter = shape & box
        inter_volume = float(inter.volume) if inter else 0.0
        distance = 0.0 if inter_volume > 1e-9 else float(shape.distance_to(box))
        keepout = {
            "box_mm": {"min_mm": lo, "max_mm": hi},
            "intersection_volume_mm3": round(inter_volume, 6),
            "min_distance_mm": round(distance, 6),
        }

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
        "bend_radius_mm": round(min(bend_radii), 6) if bend_radii else None,
        "keepout": keepout,
    }


def flat_pattern(p):
    """展開寸法と曲げ線位置（docstring の近似式）。"""
    if p.get("part_type", "l_bracket") == "flat_panel":
        return p["width_mm"], []
    width, height, t = p["width_mm"], p["height_mm"], p["thickness_mm"]
    r = p.get("bend_radius_mm", 0) or 0
    if bend_note(p) is not None:
        r = 0
    if r > 0:
        k_factor = p.get("k_factor", 0.5)
        if k_factor is None:
            raise ValueError("k_factor が解決できていないため展開幅を計算できない")
        bend_allowance = math.pi / 2 * (r + k_factor * t)
        flat_width = width + height - 2 * (r + t) + bend_allowance
        bend_lines = [width - (r + t), width - (r + t) + bend_allowance]
    else:
        flat_width = width + height - t
        bend_lines = [width - t]
    return flat_width, bend_lines


def export_dxf_flat(p, path):
    import ezdxf

    flat_width, bend_lines = flat_pattern(p)
    length = p["length_mm"]
    doc = ezdxf.new("R2010")
    doc.units = ezdxf.units.MM
    if "BEND" not in doc.layers:
        doc.layers.add("BEND")
    msp = doc.modelspace()
    msp.add_lwpolyline(
        [(0, 0), (length, 0), (length, flat_width), (0, flat_width)],
        close=True)
    for h in p.get("holes", []):
        for x, y in h.get("centers_mm", []):
            msp.add_circle((x, y), h["diameter_mm"] / 2.0)
    for y in bend_lines:
        msp.add_line((0, y), (length, y), dxfattribs={"layer": "BEND"})
    doc.saveas(str(path))


def measure_dxf(path):
    import ezdxf

    doc = ezdxf.readfile(str(path))
    points = []
    circles = []
    bend_lines = []
    for e in doc.modelspace():
        kind = e.dxftype()
        if kind == "LWPOLYLINE":
            points.extend((float(x), float(y)) for x, y, *_ in e.get_points())
        elif kind == "LINE":
            start, end = e.dxf.start, e.dxf.end
            if e.dxf.layer == "BEND":
                bend_lines.append(round(float(start.y), 6))
            else:
                points.extend([(float(start.x), float(start.y)),
                               (float(end.x), float(end.y))])
        elif kind == "CIRCLE":
            c = e.dxf.center
            circles.append({
                "center_mm": [round(float(c.x), 6), round(float(c.y), 6)],
                "diameter_mm": round(float(e.dxf.radius) * 2.0, 6),
            })
    if not points:
        raise ValueError("DXF読み戻しで輪郭が得られなかった")
    xs = [pt[0] for pt in points]
    ys = [pt[1] for pt in points]
    return {
        "outline_min_mm": [round(min(xs), 6), round(min(ys), 6)],
        "outline_max_mm": [round(max(xs), 6), round(max(ys), 6)],
        "outline_size_mm": [round(max(xs) - min(xs), 6),
                            round(max(ys) - min(ys), 6)],
        "circles": sorted(circles,
                          key=lambda c: (c["center_mm"][0], c["center_mm"][1])),
        "bend_lines_mm": sorted(bend_lines),
    }


def cmd_generate(request_path):
    req = json.loads(Path(request_path).read_text(encoding="utf-8"))
    params = req["params"]
    outputs = req.get("outputs", [])
    validate_params(params)
    for o in outputs:
        if o.get("format") not in ("step", "stl", "dxf"):
            raise ValueError(f"未対応の書き出し形式: {o.get('format')!r}")
        if not o.get("path"):
            raise ValueError("outputs.path が必要")

    from build123d import export_step, export_stl, import_step

    keepout_box = params.get("keepout_box_mm")
    part = quiet(build, params)
    result = {
        "ok": True,
        "mode": "generate",
        "generated": quiet(measure, part, keepout_box),
        "bend_note": bend_note(params),
        "files": [],
        "readback": None,
        "readback_error": None,
        "dxf_readback": None,
        "dxf_error": None,
    }
    step_path = None
    dxf_path = None
    for o in outputs:
        path = Path(o["path"])
        path.parent.mkdir(parents=True, exist_ok=True)
        if o["format"] == "step":
            quiet(export_step, part, str(path))
            step_path = path
        elif o["format"] == "dxf":
            if params.get("k_factor", 0.5) is None and (params.get("bend_radius_mm") or 0) > 0:
                # K が解決できていない（表の範囲外・明示宣言なし）場合は
                # 既定値で代用して製造用DXFを書かない。判定側で未検証になる。
                result["dxf_error"] = "K係数が解決できていないためDXFを書き出していない"
                continue
            quiet(export_dxf_flat, params, path)
            dxf_path = path
        else:
            quiet(export_stl, part, str(path))
        result["files"].append({
            "format": o["format"],
            "path": str(path),
            "bytes": path.stat().st_size,
        })
    if dxf_path is not None:
        try:
            result["dxf_readback"] = quiet(measure_dxf, dxf_path)
        except Exception as e:
            result["dxf_error"] = f"{type(e).__name__}: {e}"
    if step_path is not None:
        try:
            back = quiet(import_step, str(step_path))
            measured = quiet(measure, back, keepout_box)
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


def cmd_measure(step_path, keepout_box=None):
    from build123d import import_step

    try:
        shape = quiet(import_step, str(step_path))
        measured = quiet(measure, shape, keepout_box)
        # 壊れた STEP は例外にならず空形状で返ることがある（実測）。
        if measured["solid_count"] == 0 or measured["face_count"] == 0:
            return fail("STEP読み戻し失敗: 形状が得られなかった（空形状）")
    except Exception as e:
        return fail(f"STEP読み戻し失敗: {type(e).__name__}: {e}")
    json.dump({
        "ok": True,
        "mode": "measure",
        "generated": None,
        "bend_note": None,
        "files": [],
        "readback": measured,
        "readback_error": None,
        "dxf_readback": None,
        "dxf_error": None,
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
    mea.add_argument("--keepout-box", help="keepout箱のJSON（min_mm/max_mm）")
    args = ap.parse_args(argv)
    try:
        if args.mode == "generate":
            return cmd_generate(args.request)
        keepout_box = json.loads(args.keepout_box) if args.keepout_box else None
        return cmd_measure(args.step, keepout_box)
    except Exception as e:
        log(f"error: {type(e).__name__}: {e}")
        return fail(f"{type(e).__name__}: {e}")


if __name__ == "__main__":
    sys.exit(main())
