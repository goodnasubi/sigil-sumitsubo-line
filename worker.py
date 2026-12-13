#!/usr/bin/env python3
"""Sumitsubo 段2・段3 幾何ワーカー（build123d、別プロセス境界）。

生成と測定だけを行い、合否判定はしない（判定は judge.sigil。ADR 0001 決定4）。
標準出力は JSON のみ、診断は標準エラー。終了コードは成功時0、失敗時2。
失敗時も標準出力へ {"ok": false, "error": ...} を出す。

使い方:
  worker.py generate --request <要求JSONファイル>
  worker.py measure  --step <STEPファイル> [--keepout-box <JSON>]
  worker.py assembly --request <要求JSONファイル>   （段5c）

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

段5d 名前つき形状要素（named_features）: part_type が定める名前
（l_bracket: base.bottom / base.top / base.front / wall.outer /
wall.inner / wall.top / end.x0 / end.x1、flat_panel: panel.bottom /
panel.top / panel.edge_x0 / panel.edge_x1 / panel.edge_y0 /
panel.edge_y1）と穴グループ hole:<穴id> を、実形状の平面・円筒面から
幾何で特定して測定する（平面は法線・面上の点・面積、穴は軸中心・
軸方向・直径）。面の番号は使わない。特定できない要素は一覧に
入れず、判定側で理由付き不合格になる。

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

段5c アセンブリ測定（assembly モード）:
  要求 JSON は instances（part は生成パラメータ、external_step は STEP の
  パス、keepout_box は箱。part/external は配置 placement
  {translation_mm, rotation {axis, angle_deg}} を持ち、原点まわりの回転の
  あと平行移動する）、interference（min_gap_mm、contact_allowed、
  pair_overrides。前段の絞り込みにだけ使う）、constraints（同軸・面接触）、
  prune（前段の絞り込みをするか）、outputs（step/stl）を持つ。
  全部品対について、外形箱の間隔（aabb_gap_mm）を測り、要求すきま以上に
  離れた対は前段で外す（pruned_by_aabb。外した対は実形状でも必ずすきま
  以上なので見落としは起きない）。残った対は交差体積・最小距離・最近点・
  平面接触の面積と法線を測る。接触面積は、向かい合って同一平面にある
  平面どうしの交差面積の和である（曲面どうしの接触面積は測らず、
  contact_area_mm2 は 0.0、contact_normal は null になる）。
  拘束は測定だけを行い（面接触は距離・交差体積・接触面積・法線、
  同軸は穴軸どうしの距離と角度）、合否は judge.sigil が判定する。
  keepout_box は書き出すアセンブリ形状には含めない。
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


def measure(shape, keepout_box=None, part_type=None, hole_groups=None):
    from build123d import Box, GeomType, Pos
    from OCP.BRepAdaptor import BRepAdaptor_Surface

    bb = shape.bounding_box()
    cylinders = []
    plane_faces = []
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
            plane_faces.append({
                "normal": [round(float(n.X), 6), round(float(n.Y), 6),
                           round(float(n.Z), 6)],
                "point_mm": _vec(center),
                "area_mm2": round(float(f.area), 6),
            })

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

    named_features = _named_features(
        part_type, plane_faces, holes, hole_groups or [])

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
        "named_features": named_features,
        "keepout": keepout,
    }



def _pick_plane(plane_faces, axis, sign, pick):
    """法線が axis 方向（sign 付き）の平面から、座標の最小／最大の面を選ぶ。

    同一平面に複数の面がある場合は面積の大きい方を代表にする。
    pick="min"/"max" は axis 座標の小さい／大きい側。
    """
    cands = [f for f in plane_faces
             if abs(f["normal"][axis] - sign) < 1e-6]
    if not cands:
        return None
    coords = sorted({round(f["point_mm"][axis], 6) for f in cands})
    if pick == "min":
        target = coords[0]
    elif pick == "max":
        target = coords[-1]
    else:
        raise ValueError(f"未知の pick: {pick!r}")
    same = [f for f in cands if abs(f["point_mm"][axis] - target) < 1e-6]
    return max(same, key=lambda f: f["area_mm2"])


# 型が定める名前つき平面要素: 名前 -> (軸, 法線の符号, 選び方)
_PLANE_FEATURES = {
    "l_bracket": [
        ("base.bottom", 2, -1, "min"),
        ("base.top", 2, 1, "min"),
        ("base.front", 1, -1, "min"),
        ("wall.outer", 1, 1, "max"),
        ("wall.inner", 1, -1, "max"),
        ("wall.top", 2, 1, "max"),
        ("end.x0", 0, -1, "min"),
        ("end.x1", 0, 1, "max"),
    ],
    "flat_panel": [
        ("panel.bottom", 2, -1, "min"),
        ("panel.top", 2, 1, "max"),
        ("panel.edge_x0", 0, -1, "min"),
        ("panel.edge_x1", 0, 1, "max"),
        ("panel.edge_y0", 1, -1, "min"),
        ("panel.edge_y1", 1, 1, "max"),
    ],
}


def _named_features(part_type, plane_faces, measured_holes, hole_groups):
    """名前つき形状要素を実形状の測定から組み立てる（段5d）。

    平面は法線の向きと座標で特定し、穴グループは宣言中心・直径に
    一致する測定穴軸を束ねる。特定できない要素は返さない。
    """
    features = []
    for name, axis, sign, pick in _PLANE_FEATURES.get(part_type, []):
        face = _pick_plane(plane_faces, axis, sign, pick)
        if face is None:
            continue
        # base.top と wall.top が同じ面を指す場合（壁が無い等）は
        # base.top としてだけ出し、wall.top は特定できないものとする。
        if name == "wall.top" and any(
                f["name"] == "base.top"
                and f["point_mm"][2] == face["point_mm"][2]
                for f in features):
            continue
        if name == "wall.inner" and any(
                f["name"] == "base.front"
                and f["point_mm"][1] == face["point_mm"][1]
                for f in features):
            continue
        features.append({
            "name": name,
            "kind": "plane",
            "normal": face["normal"],
            "point_mm": face["point_mm"],
            "area_mm2": face["area_mm2"],
        })
    holes_list = list(measured_holes.values())
    used_holes = set()
    for group in hole_groups:
        gid = group.get("id")
        if not gid:
            continue
        axes = []
        for center in group.get("centers_mm", []):
            # 対応付けは未使用の最近傍穴を返すだけにし、公差内のずれか
            # どうかの判定は judge.sigil に委ねる（測定／判定境界）。
            # 固定閾値で足切りすると、公差内のずれを誤って不合格にする。
            match = None
            best_d2 = None
            for idx, h in enumerate(holes_list):
                if idx in used_holes:
                    continue
                d2 = ((h["center_mm"][0] - center[0]) ** 2
                      + (h["center_mm"][1] - center[1]) ** 2)
                if best_d2 is None or d2 < best_d2:
                    best_d2 = d2
                    match = h
                    match_idx = idx
            if match is not None:
                used_holes.add(match_idx)
                axes.append({
                    "center_mm": match["center_mm"],
                    "axis_direction": match["axis_direction"],
                    "diameter_mm": match["diameter_mm"],
                })
        features.append({
            "name": f"hole:{gid}",
            "kind": "hole_group",
            "axes": axes,
            "declared_center_count": len(group.get("centers_mm", [])),
        })
    return features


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
        "generated": quiet(measure, part, keepout_box,
                           params.get("part_type"), params.get("holes")),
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
            measured = quiet(measure, back, keepout_box,
                             params.get("part_type"), params.get("holes"))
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


def cmd_measure(step_path, keepout_box=None, part_type=None, hole_groups=None):
    from build123d import import_step

    try:
        shape = quiet(import_step, str(step_path))
        measured = quiet(measure, shape, keepout_box, part_type, hole_groups)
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


# --- 段5c: アセンブリ測定 ---

def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _vec3(v, what):
    if not isinstance(v, list) or len(v) != 3 or any(not _is_num(x) for x in v):
        raise ValueError(f"{what} は数値3要素が必要: {v!r}")
    return [float(x) for x in v]


def rotation_matrix(axis, angle_deg):
    """軸＋角度の回転行列（Rodrigues）。配置の点・方向の変換に使う。"""
    ax = _vec3(axis, "placement.rotation.axis")
    norm = math.sqrt(sum(x * x for x in ax))
    if norm <= 0:
        raise ValueError("placement.rotation.axis は零ベクトルにできない")
    x, y, z = [v / norm for v in ax]
    if not _is_num(angle_deg):
        raise ValueError(f"placement.rotation.angle_deg は数値が必要: {angle_deg!r}")
    th = math.radians(float(angle_deg))
    c, s, t = math.cos(th), math.sin(th), 1.0 - math.cos(th)
    return [
        [t * x * x + c, t * x * y - s * z, t * x * z + s * y],
        [t * x * y + s * z, t * y * y + c, t * y * z - s * x],
        [t * x * z - s * y, t * y * z + s * x, t * z * z + c],
    ]


def placement_transform(placement):
    """配置（回転行列と平行移動）。原点まわりの回転のあと平行移動する。"""
    if not isinstance(placement, dict):
        raise ValueError(f"placement はオブジェクトが必要: {placement!r}")
    translation = _vec3(placement.get("translation_mm"),
                         "placement.translation_mm")
    rotation = placement.get("rotation")
    if not isinstance(rotation, dict):
        raise ValueError(f"placement.rotation はオブジェクトが必要: {rotation!r}")
    matrix = rotation_matrix(rotation.get("axis"), rotation.get("angle_deg"))
    return matrix, translation


def transform_point(matrix, translation, point):
    return [round(sum(matrix[i][j] * point[j] for j in range(3)) + translation[i], 6)
            for i in range(3)]


def transform_direction(matrix, direction):
    return [round(sum(matrix[i][j] * direction[j] for j in range(3)), 6)
            for i in range(3)]


def apply_placement(shape, placement):
    from build123d import Location
    from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec

    matrix, translation = placement_transform(placement)
    rotation = placement["rotation"]
    axis = _vec3(rotation.get("axis"), "placement.rotation.axis")
    norm = math.sqrt(sum(x * x for x in axis))
    trsf = gp_Trsf()
    trsf.SetRotation(
        gp_Ax1(gp_Pnt(0, 0, 0),
               gp_Dir(axis[0] / norm, axis[1] / norm, axis[2] / norm)),
        math.radians(float(rotation["angle_deg"])))
    trsf.SetTranslationPart(gp_Vec(*translation))
    return shape.moved(Location(trsf)), matrix, translation


def shape_aabb(shape):
    bb = shape.bounding_box()
    return ([float(bb.min.X), float(bb.min.Y), float(bb.min.Z)],
            [float(bb.max.X), float(bb.max.Y), float(bb.max.Z)])


def aabb_gap(a_min, a_max, b_min, b_max):
    """軸平行の外形箱どうしの距離（重なる・触れる場合は 0）。"""
    sq = 0.0
    for i in range(3):
        d = max(a_min[i] - b_max[i], b_min[i] - a_max[i], 0.0)
        sq += d * d
    return math.sqrt(sq)


def contact_pair_names(entry):
    """contact_allowed の1件（対の配列、または pair を持つオブジェクト）から対を取り出す。"""
    pair = entry.get("pair") if isinstance(entry, dict) else entry
    if (isinstance(pair, list) and len(pair) == 2
            and all(isinstance(x, str) for x in pair)):
        return pair
    return None


def pair_required_gap(interference, a, b):
    """対の要求すきま（前段の絞り込み専用。合否判定は judge.sigil が行う）。"""
    required = interference.get("min_gap_mm", 0.0)
    for entry in interference.get("pair_overrides", []) or []:
        if isinstance(entry, dict) and contact_pair_names(entry) is not None:
            pair = contact_pair_names(entry)
            if set(pair) == {a, b} and _is_num(entry.get("min_gap_mm")):
                required = float(entry["min_gap_mm"])
    for entry in interference.get("contact_allowed", []) or []:
        pair = contact_pair_names(entry)
        if pair is not None and set(pair) == {a, b}:
            required = 0.0
    return float(required)


def planar_contact(shape_a, shape_b, max_offset=1e-6):
    """向かい合う平面どうしの接触面積と法線（a 側）を測る。

    面どうしの間隔が max_offset 以内の対について、b 側の面を a 側の
    平面へ射影した重なり面積を測る（max_offset が既定値の場合は
    同一平面の接触面積。面接触拘束では許容差 tol_mm を渡し、許容差内の
    近接でも向かい合う平面の重なりがあるかを測る）。
    曲面どうしの接触は面積 0.0・法線 null として返す（測れないものを
    測れたことにしない。判定側は面積・法線の宣言がある場合に扱う）。
    """
    from build123d import Location
    from build123d import GeomType

    def planar_faces(shape):
        faces = []
        for f in shape.faces():
            gt = f.geom_type
            if callable(gt):
                gt = gt()
            if gt != GeomType.PLANE:
                continue
            try:
                n = f.normal_at()
            except Exception:
                continue
            faces.append((f, [float(n.X), float(n.Y), float(n.Z)],
                          [float(f.center().X), float(f.center().Y),
                           float(f.center().Z)]))
        return faces

    total = 0.0
    best_area = 0.0
    best_normal = None
    for fa, na, ca in planar_faces(shape_a):
        for fb, nb, cb in planar_faces(shape_b):
            dot = sum(na[i] * nb[i] for i in range(3))
            if dot > -0.999999:
                continue
            signed_offset = sum((cb[i] - ca[i]) * na[i] for i in range(3))
            if abs(signed_offset) > max_offset:
                continue
            projected = fb.moved(Location(tuple(
                -signed_offset * na[i] for i in range(3))))
            common = fa & projected
            area = float(common.area) if common else 0.0
            if area > 1e-9:
                total += area
                if area > best_area:
                    best_area = area
                    best_normal = [round(v, 6) for v in na]
    return round(total, 6), best_normal


def pair_measure(name_a, shape_a, name_b, shape_b, required_gap, prune,
                 aabb_a=None, aabb_b=None, contact_max_offset=1e-6):
    a_min, a_max = aabb_a if aabb_a is not None else shape_aabb(shape_a)
    b_min, b_max = aabb_b if aabb_b is not None else shape_aabb(shape_b)
    gap = aabb_gap(a_min, a_max, b_min, b_max)
    result = {
        "a": name_a,
        "b": name_b,
        "pruned_by_aabb": False,
        "aabb_gap_mm": round(gap, 6),
        "intersection_volume_mm3": None,
        "min_distance_mm": None,
        "closest_points_mm": None,
        "contact_area_mm2": None,
        "contact_normal": None,
    }
    if prune and gap > 0.0 and gap >= required_gap:
        # 膨らませた外形箱が重ならない対は、実形状でも要求すきま以上
        # 離れている（外形箱の距離以下にはならない）ため詳細段を省く。
        result["pruned_by_aabb"] = True
        return result
    common = shape_a.intersect(shape_b)
    volume = sum(float(s.volume) for s in common.solids()) if common else 0.0
    result["intersection_volume_mm3"] = round(volume, 6)
    if volume > 1e-9:
        result["min_distance_mm"] = 0.0
        result["contact_area_mm2"] = 0.0
        return result
    distance, point_a, point_b = shape_a.distance_to_with_closest_points(shape_b)
    result["min_distance_mm"] = round(float(distance), 6)
    result["closest_points_mm"] = [_vec(point_a), _vec(point_b)]
    if distance <= contact_max_offset:
        area, normal = planar_contact(shape_a, shape_b, contact_max_offset)
        result["contact_area_mm2"] = area
        result["contact_normal"] = normal
    else:
        result["contact_area_mm2"] = 0.0
    return result


def line_distance(p1, d1, p2, d2):
    """2直線の距離と角度（度）。方向は単位ベクトル前提で正規化する。"""
    def unit(d):
        n = math.sqrt(sum(x * x for x in d))
        return [x / n for x in d] if n > 0 else [0.0, 0.0, 0.0]

    u, v = unit(d1), unit(d2)
    dot = max(-1.0, min(1.0, sum(u[i] * v[i] for i in range(3))))
    angle = math.degrees(math.acos(abs(dot)))
    w = [p1[i] - p2[i] for i in range(3)]
    a, b, c = 1.0, dot, 1.0
    d = sum(u[i] * w[i] for i in range(3))
    e = sum(v[i] * w[i] for i in range(3))
    denom = a * c - b * b
    if abs(denom) < 1e-12:
        # 平行な直線: 点と直線の距離
        proj = sum(w[i] * u[i] for i in range(3))
        dist = math.sqrt(max(0.0, sum(x * x for x in w) - proj * proj))
    else:
        sc = (b * e - c * d) / denom
        tc = (a * e - b * d) / denom
        closest = [w[i] + sc * u[i] - tc * v[i] for i in range(3)]
        dist = math.sqrt(sum(x * x for x in closest))
    return dist, angle


def find_hole_axis(shape, matrix, translation, center_mm):
    """宣言した部品ローカル穴中心（[x, y]、軸はローカル z 方向）に対応する
    円筒面の軸を、配置後の形状から探す。見つからなければ None。"""
    if (not isinstance(center_mm, list) or len(center_mm) != 2
            or any(not _is_num(x) for x in center_mm)):
        raise ValueError(f"同軸拘束の center_mm は数値2要素が必要: {center_mm!r}")
    expected_point = transform_point(
        matrix, translation, [float(center_mm[0]), float(center_mm[1]), 0.0])
    expected_dir = transform_direction(matrix, [0.0, 0.0, 1.0])
    measured = measure(shape)
    best = None
    for cyl in measured["cylindrical_faces"]:
        dist, angle = line_distance(
            expected_point, expected_dir,
            cyl["axis_location_mm"], cyl["axis_direction"])
        if angle > 5.0:
            continue
        if best is None or dist < best[0]:
            best = (dist, cyl)
    if best is None or best[0] > 1.0:
        return None
    cyl = best[1]
    return {
        "location_mm": cyl["axis_location_mm"],
        "direction": cyl["axis_direction"],
        "radius_mm": cyl["radius_mm"],
    }


def constraint_measure(constraint, shapes, transforms):
    kind = constraint.get("kind")
    result = {
        "id": constraint.get("id"),
        "kind": kind,
        "a": constraint.get("a"),
        "b": constraint.get("b"),
    }
    if kind == "face_contact":
        name_a, name_b = constraint.get("a"), constraint.get("b")
        if name_a not in shapes or name_b not in shapes:
            raise ValueError(f"面接触拘束のインスタンスが無い: {constraint!r}")
        tol = constraint.get("tol_mm")
        if not _is_num(tol) or tol < 0:
            raise ValueError(f"面接触拘束の tol_mm が不正: {constraint!r}")
        measured = pair_measure(name_a, shapes[name_a], name_b, shapes[name_b],
                                0.0, False, contact_max_offset=max(float(tol), 1e-9))
        result.update({
            "intersection_volume_mm3": measured["intersection_volume_mm3"],
            "min_distance_mm": measured["min_distance_mm"],
            "closest_points_mm": measured["closest_points_mm"],
            "contact_area_mm2": measured["contact_area_mm2"],
            "contact_normal": measured["contact_normal"],
        })
        return result
    if kind == "coaxial":
        axes = {}
        for side in ("a", "b"):
            decl = constraint.get(side)
            if not isinstance(decl, dict) or decl.get("instance") not in shapes:
                raise ValueError(f"同軸拘束の {side} が不正: {constraint!r}")
            name = decl["instance"]
            matrix, translation = transforms[name]
            axes[side] = find_hole_axis(shapes[name], matrix, translation,
                                        decl.get("center_mm"))
        result["axis_a"] = axes["a"]
        result["axis_b"] = axes["b"]
        if axes["a"] is None or axes["b"] is None:
            result["axis_distance_mm"] = None
            result["axis_angle_deg"] = None
        else:
            dist, angle = line_distance(
                axes["a"]["location_mm"], axes["a"]["direction"],
                axes["b"]["location_mm"], axes["b"]["direction"])
            result["axis_distance_mm"] = round(dist, 6)
            result["axis_angle_deg"] = round(angle, 6)
        return result
    raise ValueError(f"未知の拘束 kind: {kind!r}")


def basic_measure(shape):
    bb_min, bb_max = shape_aabb(shape)
    is_valid = shape.is_valid
    if callable(is_valid):
        is_valid = is_valid()
    return {
        "bbox_min_mm": [round(v, 6) for v in bb_min],
        "bbox_max_mm": [round(v, 6) for v in bb_max],
        "bbox_size_mm": [round(bb_max[i] - bb_min[i], 6) for i in range(3)],
        "volume_mm3": round(float(shape.volume), 6),
        "solid_count": len(shape.solids()),
        "is_valid": bool(is_valid),
    }


def cmd_assembly(request_path):
    req = json.loads(Path(request_path).read_text(encoding="utf-8"))
    instances = req.get("instances")
    if not isinstance(instances, list) or not instances:
        raise ValueError("instances は空でない一覧が必要")
    outputs = req.get("outputs", [])
    for o in outputs:
        if o.get("format") not in ("step", "stl"):
            raise ValueError(f"アセンブリの未対応の書き出し形式: {o.get('format')!r}")
        if not o.get("path"):
            raise ValueError("outputs.path が必要")
    interference = req.get("interference") or {}
    if not _is_num(interference.get("min_gap_mm")):
        raise ValueError("interference.min_gap_mm は数値が必要")
    prune = req.get("prune", True) is not False

    from build123d import Box, Compound, Pos, export_step, export_stl, import_step

    shapes = {}
    transforms = {}
    kinds = {}
    children = []
    for inst in instances:
        name = inst.get("instance")
        kind = inst.get("kind")
        if not isinstance(name, str) or not name or name in shapes:
            raise ValueError(f"インスタンス名が不正か重複: {name!r}")
        if kind == "part":
            params = inst.get("params") or {}
            validate_params(params)
            shape = quiet(build, params)
        elif kind == "external_step":
            step_path = inst.get("step_path")
            if not step_path:
                raise ValueError(f"external_step の step_path が無い: {name}")
            shape = quiet(import_step, str(step_path))
            if len(shape.solids()) == 0:
                raise ValueError(f"外部STEPから形状が得られなかった: {name}")
        elif kind == "keepout_box":
            box = inst.get("box_mm")
            validate_keepout_box(box)
            lo, hi = box["min_mm"], box["max_mm"]
            size = [hi[i] - lo[i] for i in range(3)]
            shape = Pos(lo[0] + size[0] / 2, lo[1] + size[1] / 2,
                        lo[2] + size[2] / 2) * Box(*size)
            shapes[name] = shape
            transforms[name] = ([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0],
                                 [0.0, 0.0, 1.0]], [0.0, 0.0, 0.0])
            kinds[name] = kind
            continue
        else:
            raise ValueError(f"未知のインスタンス kind: {kind!r}")
        shape, matrix, translation = apply_placement(shape, inst.get("placement"))
        shape.label = name
        shapes[name] = shape
        transforms[name] = (matrix, translation)
        kinds[name] = kind
        children.append(shape)

    names = [inst["instance"] for inst in instances]
    # 外形箱はインスタンスごとに1回だけ測る（全対の結果を返すため
    # 対の列挙自体は O(n^2) だが、詳細測定は前段で絞った対だけになる）
    aabbs = {name: shape_aabb(shapes[name]) for name in names}
    pairs = []
    for i, name_a in enumerate(names):
        for name_b in names[i + 1:]:
            required = pair_required_gap(interference, name_a, name_b)
            pairs.append(quiet(pair_measure, name_a, shapes[name_a],
                               name_b, shapes[name_b], required, prune,
                               aabbs[name_a], aabbs[name_b]))
    constraints = [
        quiet(constraint_measure, c, shapes, transforms)
        for c in req.get("constraints", []) or []
    ]

    compound = Compound(label=req.get("name") or "assembly", children=children)
    result = {
        "ok": True,
        "mode": "assembly",
        "name": req.get("name"),
        "prune": prune,
        "generated": basic_measure(compound),
        "readback": None,
        "readback_error": None,
        "files": [],
        "instances": [
            dict({"instance": name, "kind": kinds[name]},
                 **basic_measure(shapes[name]))
            for name in names
        ],
        "pairs": pairs,
        "constraints": constraints,
    }
    step_path = None
    for o in outputs:
        path = Path(o["path"])
        path.parent.mkdir(parents=True, exist_ok=True)
        if o["format"] == "step":
            quiet(export_step, compound, str(path))
            step_path = path
        else:
            quiet(export_stl, compound, str(path))
        result["files"].append({
            "format": o["format"],
            "path": str(path),
            "bytes": path.stat().st_size,
        })
    if step_path is not None:
        try:
            back = quiet(import_step, str(step_path))
            measured = basic_measure(back)
            if measured["solid_count"] == 0:
                result["readback_error"] = "STEP読み戻しで形状が得られなかった（空形状）"
            else:
                measured["children"] = sorted(
                    c.label for c in back.children) if back.children else []
                result["readback"] = measured
        except Exception as e:
            result["readback_error"] = f"{type(e).__name__}: {e}"
    json.dump(result, sys.stdout, ensure_ascii=False)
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
    mea.add_argument("--part-type", help="部品型（名前つき形状要素の特定用、段5d）")
    mea.add_argument("--holes", help="穴グループのJSON（id/centers_mm/diameter_mm、段5d）")
    asm = sub.add_parser("assembly")
    asm.add_argument("--request", required=True)
    args = ap.parse_args(argv)
    try:
        if args.mode == "generate":
            return cmd_generate(args.request)
        if args.mode == "assembly":
            return cmd_assembly(args.request)
        keepout_box = json.loads(args.keepout_box) if args.keepout_box else None
        hole_groups = json.loads(args.holes) if args.holes else None
        return cmd_measure(args.step, keepout_box, args.part_type, hole_groups)
    except Exception as e:
        log(f"error: {type(e).__name__}: {e}")
        return fail(f"{type(e).__name__}: {e}")


if __name__ == "__main__":
    sys.exit(main())
