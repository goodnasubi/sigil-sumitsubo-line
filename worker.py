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
      "part_type": "l_bracket" | "flat_panel" | "round_flange" |
                   "stepped_shaft",
      "length_mm": 80, "width_mm": 40, "height_mm": 30,
      "thickness_mm": 3.0, "bend_radius_mm": 3.0, "k_factor": 0.5,
      "holes": [{"centers_mm": [[10,10], ...], "diameter_mm": 4.5}],
      "keepout_box_mm": {"min_mm": [0,0,10], "max_mm": [80,30,30]}
    },
    "outputs": [{"format": "step", "path": "out/part.step"},
                {"format": "stl",  "path": "out/part.stl"},
                {"format": "dxf",  "path": "out/part.dxf"}]
  }

形状: part_type で切り替える（段5a・5f）。
- l_bracket: 板金 L 字ブラケット。原点は底面フランジの角、x=長さ、y=幅、z=高さ。
- flat_panel: 板金平板パネル（曲げなし）。原点は板の角、x=length、y=width、
  z=板厚。height_mm は使わず、DXF輪郭は length x width そのままで曲げ線は無い。
- round_flange: 切削の丸フランジ（段5f）。軸は z、原点は外形箱の角で
  中心は (outer_diameter/2, outer_diameter/2)、z=0 が底面。length_mm /
  width_mm は外径、thickness_mm / height_mm はフランジ厚さ。穴（中央穴・
  円周穴）は z 方向に貫通する。DXF（板金展開）は対象外。
- stepped_shaft: 切削の段付きシャフト（段5f）。軸は z、原点は外形箱の
  角で中心は (最大段径/2, 最大段径/2)。params.steps の各段
  {id, diameter_mm（生成径。はめあい偏差帯の中点）, length_mm, z_min_mm,
  z_max_mm} を z 方向に積む。DXF は対象外。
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
panel.edge_y1、round_flange: flange.bottom / flange.top / flange.outer、
stepped_shaft: shaft.face0..faceN（段境界の端面・肩面）と
shaft:<段id>（段の円筒面））と穴グループ hole:<穴id> を、実形状の平面・円筒面から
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

段5e AP242意味的PMI（params.pmi が与えられた部品仕様だけ）:
  駆動部が仕様の宣言（寸法公差・板厚・穴径・datums・
  geometric_tolerances・材料名/密度・注記要求）を params.pmi として渡す。
  ワーカーは OCP を直接使い、write.step.schema=AP242DIS、
  STEPCAFControl_Writer.SetDimTolMode(True)（材料・検証特性も）で
  意味的PMIを書き出す。板厚はサイズ寸法でなく2面間の線形距離寸法で
  書く（サイズ寸法は付着面が片方しか読み戻せない実測のため）。
  許容差は tol_plus / tol_minus とも非負の大きさで渡す（負の下限を
  渡すとファイルの lower_bound の符号が反転する実測のため、負値は
  受け付けない）。注記自由文と図形PMIは書かない（注記は OCCT XDE
  では STEP に書けない実測。要求は pmi_write に記録し、判定側で
  未検証になる）。PMI宣言の無い部品とap242宣言の無いアセンブリは従来どおり AP214
  （ADR 0006 未決定事項3の決定）。
  読み戻しは STEPCAFControl_Reader.SetGDTMode(True) で行い、項目ごとの
  種類・値・許容差・データム参照・付着面幾何、材料、検証特性
  （体積・重心）、FILE_SCHEMA、STEPテキストの TOLERANCE_VALUE
  （lower_bound / upper_bound）を pmi_readback として返す。合否判定は
  judge.sigil が仕様と照合して行う。データムは参照ごとにラベルが
  増えるため、名前と付着面幾何で重複をまとめる。
"""
import argparse
import copy
import ctypes
import json
import math
import os
import re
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
    if part_type not in ("l_bracket", "flat_panel", "u_channel",
                         "round_flange", "stepped_shaft", "spacer"):
        raise ValueError(f"params.part_type が未知の部品型: {part_type!r}")
    keys = ("length_mm", "width_mm", "thickness_mm")
    if part_type in ("l_bracket", "u_channel", "round_flange",
                     "stepped_shaft", "spacer"):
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
    if part_type == "u_channel":
        if p["height_mm"] <= p["thickness_mm"]:
            raise ValueError("height_mm は thickness_mm より大きい必要がある")
        if 2 * p["thickness_mm"] >= p["width_mm"]:
            raise ValueError("2 * thickness_mm は width_mm（底幅）未満が必要")
    if part_type in ("round_flange", "spacer") and p["length_mm"] != p["width_mm"]:
        raise ValueError(f"{part_type} の length_mm / width_mm は外径で一致が必要")
    steps = p.get("steps", []) or []
    if part_type == "stepped_shaft":
        if not isinstance(steps, list) or len(steps) < 2:
            raise ValueError("stepped_shaft の params.steps は2段以上が必要")
        z = 0.0
        for st in steps:
            for k in ("diameter_mm", "length_mm", "z_min_mm", "z_max_mm"):
                v = st.get(k)
                if not _is_num(v):
                    raise ValueError(f"steps.{k} は数値が必要: {v!r}")
            if st["diameter_mm"] <= 0 or st["length_mm"] <= 0:
                raise ValueError("steps の径・長さは正の数値が必要")
            if abs(st["z_min_mm"] - z) > 1e-6 \
                    or abs(st["z_max_mm"] - (z + st["length_mm"])) > 1e-6:
                raise ValueError("steps の z 範囲が段長さの積み上げと一致しない")
            z = st["z_max_mm"]
        if abs(z - p["height_mm"]) > 1e-6:
            raise ValueError("steps の長さ合計が height_mm（全体長さ）と一致しない")
    elif steps:
        raise ValueError(f"part_type {part_type} に params.steps は指定できない")
    holes = p.get("holes", [])
    if not isinstance(holes, list):
        raise ValueError("params.holes は一覧が必要")
    if part_type == "stepped_shaft" and holes:
        raise ValueError("stepped_shaft に params.holes は指定できない")
    for h in holes:
        d = h.get("diameter_mm")
        if not isinstance(d, (int, float)) or isinstance(d, bool) or d <= 0:
            raise ValueError(f"holes.diameter_mm は正の数値が必要: {d!r}")
        r = d / 2.0
        for c in h.get("centers_mm", []):
            if len(c) != 2:
                raise ValueError(f"穴中心は [x, y] が必要: {c!r}")
            x, y = c
            if part_type in ("round_flange", "spacer"):
                cx = cy = p["length_mm"] / 2.0
                if math.hypot(x - cx, y - cy) + r > p["length_mm"] / 2.0 + 1e-9:
                    raise ValueError(
                        f"穴がフランジ外形からはみ出す: center={c!r} diameter={d!r}")
                continue
            if not (r <= x <= p["length_mm"] - r and r <= y <= p["width_mm"] - r):
                raise ValueError(f"穴が底板からはみ出す: center={c!r} diameter={d!r}")
            if part_type == "l_bracket" and y + r > p["width_mm"] - p["thickness_mm"]:
                raise ValueError(f"穴が壁と重なる: center={c!r} diameter={d!r}")
            if part_type == "u_channel" and (
                    y - r < p["thickness_mm"]
                    or y + r > p["width_mm"] - p["thickness_mm"]):
                raise ValueError(f"穴が壁と重なる: center={c!r} diameter={d!r}")
    bend_r = p.get("bend_radius_mm", 0)
    if not isinstance(bend_r, (int, float)) or isinstance(bend_r, bool) or bend_r < 0:
        raise ValueError(f"params.bend_radius_mm は非負の数値が必要: {bend_r!r}")
    if part_type not in ("l_bracket", "u_channel") and bend_r > 0:
        raise ValueError(f"part_type {part_type}（曲げなし）に bend_radius_mm は指定できない")
    k_factor = p.get("k_factor", 0.5)
    if k_factor is not None and (not isinstance(k_factor, (int, float))
                                 or isinstance(k_factor, bool)
                                 or not 0 < k_factor < 1):
        raise ValueError(f"params.k_factor は 0 より大きく 1 より小さい数値か null が必要: {k_factor!r}")
    keepout = p.get("keepout_box_mm")
    if keepout is not None:
        validate_keepout_box(keepout)
    pmi = p.get("pmi")
    if pmi is not None and not isinstance(pmi, dict):
        raise ValueError(f"params.pmi はオブジェクトが必要: {pmi!r}")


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
    if p.get("part_type", "l_bracket") == "u_channel":
        r = p.get("bend_radius_mm", 0) or 0
        if r <= 0:
            return None
        width, height, t = p["width_mm"], p["height_mm"], p["thickness_mm"]
        if r > (width - 2 * t) / 2.0 or r > height - t:
            return (f"曲げ半径 {r}mm が脚長（底面の内幅の半分 "
                    f"{(width - 2 * t) / 2.0}mm、壁の高さ側 {height - t}mm）に"
                    "収まらないため曲げRを付けていない")
        for h in p.get("holes", []):
            hr = h["diameter_mm"] / 2.0
            for x, y in h.get("centers_mm", []):
                if y - hr < t + r or y + hr > width - t - r:
                    return (f"穴中心 ({x}, {y}) が曲げ接線域と重なるため"
                            "曲げRを付けていない")
        return None
    if p.get("part_type", "l_bracket") != "l_bracket":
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
    part_type = p.get("part_type", "l_bracket")
    if part_type in ("round_flange", "spacer"):
        # spacer（段6a）は height_mm（=長さ）の円柱。内径は holes の bore。
        h_cyl = p["height_mm"] if part_type == "spacer" else t
        part = Pos(length / 2, width / 2, h_cyl / 2) * Cylinder(
            radius=length / 2, height=h_cyl)
    elif part_type == "stepped_shaft":
        part = None
        for st in p["steps"]:
            seg = Pos(length / 2, width / 2,
                      (st["z_min_mm"] + st["z_max_mm"]) / 2) * Cylinder(
                          radius=st["diameter_mm"] / 2,
                          height=st["length_mm"])
            part = seg if part is None else part + seg
    elif part_type == "flat_panel":
        part = Pos(length / 2, width / 2, t / 2) * Box(length, width, t)
    elif part_type == "u_channel":
        # 底板 [0,length]x[0,width]x[0,t] と、y の両端に立つ2枚の壁
        # （y=[0,t] と y=[width-t,width]、z=[t,height]）。
        height = p["height_mm"]
        wall_h = height - t
        base = Pos(length / 2, width / 2, t / 2) * Box(length, width, t)
        wall_a = Pos(length / 2, t / 2, t + wall_h / 2) * Box(length, t, wall_h)
        wall_b = Pos(length / 2, width - t / 2, t + wall_h / 2) * Box(length, t, wall_h)
        part = base + wall_a + wall_b
    else:
        height = p["height_mm"]
        wall_h = height - t
        base = Pos(length / 2, width / 2, t / 2) * Box(length, width, t)
        wall = Pos(length / 2, width - t / 2, t + wall_h / 2) * Box(length, t, wall_h)
        part = base + wall
    r = p.get("bend_radius_mm", 0) or 0
    if r > 0 and part_type == "u_channel" and bend_note(p) is None:
        # 内側角の2辺（y=t と y=width-t、z=t、x方向の長辺）にフィレット。
        inner = [e for e in part.edges()
                 if (abs(e.center().Y - t) < 1e-6
                     or abs(e.center().Y - (width - t)) < 1e-6)
                 and abs(e.center().Z - t) < 1e-6
                 and e.length > length - 1.0]
        if len(inner) != 2:
            raise ValueError(f"曲げ内側角の辺が特定できない: {len(inner)}件")
        part = fillet(inner, radius=r)
    elif r > 0 and bend_note(p) is None:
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


def measure(shape, keepout_box=None, part_type=None, hole_groups=None, steps=None):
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
            # 外向き円筒（外形・段）と内向き円筒（穴）は面法線と
            # 軸から面中心への放射方向の内積の符号で分ける。
            center = f.center()
            try:
                n = f.normal_at()
                radial_dot = ((center.X - loc.X()) * n.X
                              + (center.Y - loc.Y()) * n.Y
                              + (center.Z - loc.Z()) * n.Z)
            except Exception:
                radial_dot = 0.0
            fbb = f.bounding_box()
            cylinders.append({
                "radius_mm": round(float(cyl.Radius()), 6),
                "axis_location_mm": [round(loc.X(), 6), round(loc.Y(), 6), round(loc.Z(), 6)],
                "axis_direction": [round(direction.X(), 6), round(direction.Y(), 6),
                                   round(direction.Z(), 6)],
                "area_mm2": round(float(f.area), 6),
                "outer": bool(radial_dot > 0),
                "z_min_mm": round(float(fbb.min.Z), 6),
                "z_max_mm": round(float(fbb.max.Z), 6),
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
    # u_channel（段6a）は両側の壁（y=0 側と y=width 側）の厚さを別々に測る。
    wall_a_thickness = None
    if part_type == "u_channel" and len(y_vals) >= 4:
        wall_a_thickness = round(y_vals[1] - y_vals[0], 6)
    # u_channel は壁ごとの高さ（底板下面から壁上端面まで）も別々に測る。
    # 底板上面（最小 z の次）より上にある上向き平面を壁上端とし、y 中央で a/b に分ける。
    wall_a_height = None
    wall_b_height = None
    if part_type == "u_channel" and len(z_vals) >= 2 and len(y_vals) >= 2:
        y_mid = (y_vals[0] + y_vals[-1]) / 2.0
        tops_a, tops_b = [], []
        for f in plane_faces:
            if f["normal"][2] > 0.999999 and f["point_mm"][2] > z_vals[1] + 1e-6:
                (tops_a if f["point_mm"][1] < y_mid else tops_b).append(
                    f["point_mm"][2])
        if tops_a:
            wall_a_height = round(max(tops_a) - z_vals[0], 6)
        if tops_b:
            wall_b_height = round(max(tops_b) - z_vals[0], 6)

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
        if c.get("outer"):
            # 外形・段の外向き円筒は穴ではない（段5f）。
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
        part_type, plane_faces, holes, hole_groups or [],
        cylinders=cylinders, steps=steps or [])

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
        "centroid_mm": _vec(shape.center()),
        "area_mm2": round(float(shape.area), 6),
        "face_count": len(faces),
        "solid_count": len(shape.solids()),
        "is_valid": bool(is_valid),
        "thickness_mm": thickness,
        "wall_thickness_mm": wall_thickness,
        "wall_a_thickness_mm": wall_a_thickness,
        "wall_a_height_mm": wall_a_height,
        "wall_b_height_mm": wall_b_height,
        "bend_count": len(bend_radii),
        "plane_offsets_mm": offsets,
        "cylindrical_faces": cylinders,
        "holes": sorted(holes.values(), key=lambda h: (h["center_mm"][0], h["center_mm"][1])),
        "bend_radius_mm": round(min(bend_radii), 6) if bend_radii else None,
        "named_features": named_features,
        "keepout": keepout,
    }



def _pick_plane(plane_faces, axis, sign, pick, side=None):
    """法線が axis 方向（sign 付き）の平面から、座標の最小／最大の面を選ぶ。

    同一平面に複数の面がある場合は面積の大きい方を代表にする。
    pick="min"/"max" は axis 座標の小さい／大きい側。
    """
    cands = [f for f in plane_faces
             if abs(f["normal"][axis] - sign) < 1e-6]
    if side is not None and cands:
        # 同じ高さの面が2枚ある型（u_channel の壁上端など）を、軸 side[0]
        # の中央より小さい側（lo）／大きい側（hi）で分ける。
        side_axis, which = side
        coords_all = [f["point_mm"][side_axis] for f in plane_faces]
        mid = (min(coords_all) + max(coords_all)) / 2.0
        cands = [f for f in cands
                 if (f["point_mm"][side_axis] < mid) == (which == "lo")]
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
    "round_flange": [
        ("flange.bottom", 2, -1, "min"),
        ("flange.top", 2, 1, "max"),
    ],
    "spacer": [
        ("spacer.bottom", 2, -1, "min"),
        ("spacer.top", 2, 1, "max"),
    ],
    "u_channel": [
        ("base.bottom", 2, -1, "min"),
        ("base.top", 2, 1, "min"),
        ("wall_a.outer", 1, -1, "min"),
        ("wall_a.inner", 1, 1, "min"),
        ("wall_a.top", 2, 1, "max", (1, "lo")),
        ("wall_b.outer", 1, 1, "max"),
        ("wall_b.inner", 1, -1, "max"),
        ("wall_b.top", 2, 1, "max", (1, "hi")),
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


def _named_features(part_type, plane_faces, measured_holes, hole_groups,
                    cylinders=None, steps=None):
    """名前つき形状要素を実形状の測定から組み立てる（段5d）。

    平面は法線の向きと座標で特定し、穴グループは宣言中心・直径に
    一致する測定穴軸を束ねる。特定できない要素は返さない。
    """
    features = []
    for spec in _PLANE_FEATURES.get(part_type, []):
        name, axis, sign, pick = spec[:4]
        face = _pick_plane(plane_faces, axis, sign, pick,
                           spec[4] if len(spec) > 4 else None)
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
    # 切削型（段5f）: フランジ外周・シャフト段の外向き円筒と、
    # シャフト段境界の端面・肩面（shaft.face0..faceN）。
    cylinders = cylinders or []
    steps = steps or []

    def axis_feature(name, cyl):
        loc = cyl["axis_location_mm"]
        d = cyl["axis_direction"]
        center = None
        if abs(d[2]) > 0.999999:
            t = -loc[2] / d[2]
            center = [round(loc[0] + t * d[0], 6), round(loc[1] + t * d[1], 6)]
        return {
            "name": name,
            "kind": "hole_group",
            "axes": [{
                "center_mm": center,
                "axis_direction": d,
                "diameter_mm": round(cyl["radius_mm"] * 2.0, 6),
                "z_min_mm": cyl.get("z_min_mm"),
                "z_max_mm": cyl.get("z_max_mm"),
            }],
            "declared_center_count": 1,
        }

    outer_cyls = [c for c in cylinders
                  if c.get("outer") and abs(c["axis_direction"][2]) > 0.999999]
    if part_type in ("round_flange", "spacer") and outer_cyls:
        # 外周は最大径の外向き円筒。
        features.append(axis_feature(
            "flange.outer" if part_type == "round_flange" else "spacer.outer",
            max(outer_cyls, key=lambda c: c["radius_mm"])))
    if part_type == "stepped_shaft" and steps:
        # 段円筒を先に特定し、段境界面は公称境界ではなく実測した
        # 段の z 範囲の境界で探す（段長さが宣言公差内でずれた
        # 既存STEPでも面の識別を失わないため。合否は judge が見る）。
        used_cyls = set()
        step_cyls = []
        for st in steps:
            match = None
            match_idx = None
            best = None
            for idx, c in enumerate(outer_cyls):
                if idx in used_cyls:
                    continue
                # 段の特定は z 範囲の重なりと径の近さで行う。合否は
                # judge.sigil が宣言帯と照合する。
                overlap = min(c["z_max_mm"], st["z_max_mm"]) - max(
                    c["z_min_mm"], st["z_min_mm"])
                if overlap <= 0:
                    continue
                score = abs(c["radius_mm"] * 2.0 - st["diameter_mm"]) \
                    - overlap
                if best is None or score < best:
                    best = score
                    match = c
                    match_idx = idx
            if match is not None:
                used_cyls.add(match_idx)
                features.append(axis_feature(f"shaft:{st['id']}", match))
            step_cyls.append(match)
        nominal_boundaries = [steps[0]["z_min_mm"]] + \
            [st["z_max_mm"] for st in steps]
        for i, nominal_z in enumerate(nominal_boundaries):
            z = nominal_z
            if i == 0 and step_cyls and step_cyls[0] is not None:
                z = step_cyls[0]["z_min_mm"]
            elif i > 0 and step_cyls[i - 1] is not None:
                z = step_cyls[i - 1]["z_max_mm"]
            cands = [f for f in plane_faces
                     if abs(abs(f["normal"][2]) - 1.0) < 1e-6
                     and abs(f["point_mm"][2] - z) < 1e-6]
            if not cands:
                continue
            face = max(cands, key=lambda f: f["area_mm2"])
            features.append({
                "name": f"shaft.face{i}",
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



# --- 段5e: AP242意味的PMIの書き出しと読み戻し（ADR 0006 決定7） ---
# 書き出しは OCP 直接（build123d export_step は GD&T を書かず AP214）。
# 判定は judge.sigil が仕様と照合する。ここでは宣言どおりに書くことと、
# 読み戻した項目をそのまま返すことだけを行う。

# 寸法id -> (種類, 付着する名前つき形状要素...)。
# linear は2平面間の線形距離寸法、diameter は円筒面への直径寸法。
_DIM_FEATURES = {
    "l_bracket": {
        "flange_length": ("linear", "end.x0", "end.x1"),
        "flange_width": ("linear", "base.front", "wall.outer"),
        "height": ("linear", "base.bottom", "wall.top"),
        "thickness": ("linear", "base.bottom", "base.top"),
    },
    "flat_panel": {
        "length": ("linear", "panel.edge_x0", "panel.edge_x1"),
        "width": ("linear", "panel.edge_y0", "panel.edge_y1"),
        "thickness": ("linear", "panel.bottom", "panel.top"),
    },
    "u_channel": {
        "length": ("linear", "end.x0", "end.x1"),
        "bottom_width": ("linear", "wall_a.outer", "wall_b.outer"),
        "wall_height": ("linear", "base.bottom", "wall_a.top"),
        "thickness": ("linear", "base.bottom", "base.top"),
    },
    "spacer": {
        "outer_diameter": ("diameter", "spacer.outer"),
        "inner_diameter": ("diameter", "hole:bore"),
        "length": ("linear", "spacer.bottom", "spacer.top"),
    },
    "round_flange": {
        "outer_diameter": ("diameter", "flange.outer"),
        "flange_thickness": ("linear", "flange.bottom", "flange.top"),
        "bore_diameter": ("diameter", "hole:bore"),
    },
    "stepped_shaft": {
        # 全体長さの付着面は段数で変わるため export 側で組み立てる。
    },
}

_GEOM_KIND_TO_OCCT = {
    "flatness": "Flatness",
    "parallelism": "Parallelism",
    "perpendicularity": "Perpendicularity",
    "position": "Position",
    "coaxiality": "Coaxiality",
    # 段6f: 形状公差3種（データム不要。付着先は円筒形状）
    "straightness": "Straightness",
    "circularity": "CircularityOrRoundness",
    "cylindricity": "Cylindricity",
    # 段6g: 傾斜度・対称度・円周振れ・全振れ（データム必須）
    "angularity": "Angularity",
    "symmetry": "Symmetry",
    "circular_runout": "CircularRunout",
    "total_runout": "TotalRunout",
    "profile_of_line": "ProfileOfLine",
    "profile_of_surface": "ProfileOfSurface",
}
_GEOM_OCCT_TO_KIND = {v: k for k, v in _GEOM_KIND_TO_OCCT.items()}


def _named_face_map(part, part_type, hole_groups, steps=None):
    """名前つき形状要素 -> 実形状の面の一覧（平面は1面、穴は中心順）。

    特定の仕方は _named_features（測定）とそろえる（法線の向きと座標、
    穴は宣言中心への最近傍で未使用の円筒面）。特定できない要素は
    一覧に入れない。
    """
    from build123d import GeomType
    from OCP.BRepAdaptor import BRepAdaptor_Surface

    plane_faces = []
    cylinders = []
    for f in part.faces():
        gt = f.geom_type
        if callable(gt):
            gt = gt()
        if gt == GeomType.PLANE:
            try:
                n = f.normal_at()
            except Exception:
                continue
            plane_faces.append({
                "face": f,
                "normal": [round(float(n.X), 6), round(float(n.Y), 6),
                           round(float(n.Z), 6)],
                "point_mm": _vec(f.center()),
                "area_mm2": round(float(f.area), 6),
            })
        elif gt == GeomType.CYLINDER:
            cyl = BRepAdaptor_Surface(f.wrapped).Cylinder()
            axis = cyl.Axis()
            loc, direction = axis.Location(), axis.Direction()
            if abs(direction.Z()) <= 0.999999:
                continue
            s = -loc.Z() / direction.Z()
            center = f.center()
            try:
                n = f.normal_at()
                radial_dot = ((center.X - loc.X()) * n.X
                              + (center.Y - loc.Y()) * n.Y
                              + (center.Z - loc.Z()) * n.Z)
            except Exception:
                radial_dot = 0.0
            fbb = f.bounding_box()
            cylinders.append({
                "face": f,
                "center_mm": [loc.X() + s * direction.X(),
                              loc.Y() + s * direction.Y()],
                "radius_mm": float(cyl.Radius()),
                "outer": bool(radial_dot > 0),
                "z_min_mm": float(fbb.min.Z),
                "z_max_mm": float(fbb.max.Z),
            })
    result = {}
    picked = {}
    for spec in _PLANE_FEATURES.get(part_type, []):
        name, axis, sign, pick = spec[:4]
        face = _pick_plane(plane_faces, axis, sign, pick,
                           spec[4] if len(spec) > 4 else None)
        if face is None:
            continue
        if name == "wall.top" and "base.top" in picked \
                and picked["base.top"]["point_mm"][2] == face["point_mm"][2]:
            continue
        if name == "wall.inner" and "base.front" in picked \
                and picked["base.front"]["point_mm"][1] == face["point_mm"][1]:
            continue
        picked[name] = face
        result[name] = [face["face"]]
    used = set()
    for group in hole_groups or []:
        gid = group.get("id")
        if not gid:
            continue
        faces = []
        for center in group.get("centers_mm", []):
            match = None
            match_idx = None
            best_d2 = None
            for idx, c in enumerate(cylinders):
                if idx in used or c.get("outer"):
                    continue
                d2 = ((c["center_mm"][0] - center[0]) ** 2
                      + (c["center_mm"][1] - center[1]) ** 2)
                if best_d2 is None or d2 < best_d2:
                    best_d2 = d2
                    match = c
                    match_idx = idx
            if match is not None:
                used.add(match_idx)
                faces.append(match["face"])
        result[f"hole:{gid}"] = faces
    # 切削型（段5f）の外向き円筒とシャフト段境界面。
    outer_cyls = [c for c in cylinders if c.get("outer")]
    if part_type in ("round_flange", "spacer") and outer_cyls:
        result["flange.outer" if part_type == "round_flange"
               else "spacer.outer"] = [
            max(outer_cyls, key=lambda c: c["radius_mm"])["face"]]
    if part_type == "stepped_shaft" and steps:
        # 段円筒を先に特定し、段境界面は実測境界で探す
        # （_named_features と同じ理由）。
        used_outer = set()
        step_cyls = []
        for st in steps:
            match = None
            match_idx = None
            best = None
            for idx, c in enumerate(outer_cyls):
                if idx in used_outer:
                    continue
                overlap = min(c["z_max_mm"], st["z_max_mm"]) - max(
                    c["z_min_mm"], st["z_min_mm"])
                if overlap <= 0:
                    continue
                score = abs(c["radius_mm"] * 2.0 - st["diameter_mm"]) - overlap
                if best is None or score < best:
                    best = score
                    match = c
                    match_idx = idx
            if match is not None:
                used_outer.add(match_idx)
                result[f"shaft:{st['id']}"] = [match["face"]]
            step_cyls.append(match)
        nominal_boundaries = [steps[0]["z_min_mm"]] + \
            [st["z_max_mm"] for st in steps]
        for i, nominal_z in enumerate(nominal_boundaries):
            z = nominal_z
            if i == 0 and step_cyls and step_cyls[0] is not None:
                z = step_cyls[0]["z_min_mm"]
            elif i > 0 and step_cyls[i - 1] is not None:
                z = step_cyls[i - 1]["z_max_mm"]
            cands = [f for f in plane_faces
                     if abs(abs(f["normal"][2]) - 1.0) < 1e-6
                     and abs(f["point_mm"][2] - z) < 1e-6]
            if cands:
                result[f"shaft.face{i}"] = [
                    max(cands, key=lambda f: f["area_mm2"])["face"]]
    return result


def _pmi_tol_values(entry, what):
    """寸法宣言から (nominal, tol_plus, tol_minus) を取り、符号を確かめる。

    tol_minus は非負の大きさでなければならない。負の値を XCAF へ渡すと
    ファイルの lower_bound が正になり意味が反転する（実測）ため弾く。
    """
    nominal = entry.get("nominal_mm", entry.get("nominal"))
    plus = entry.get("tol_plus_mm", entry.get("tol_plus"))
    minus = entry.get("tol_minus_mm", entry.get("tol_minus"))
    for label, v in (("nominal", nominal), ("tol_plus", plus),
                     ("tol_minus", minus)):
        if not _is_num(v):
            raise ValueError(f"pmi {what} の {label} は数値が必要: {v!r}")
    if plus < 0 or minus < 0:
        raise ValueError(
            f"pmi {what} の許容差は非負の大きさで渡す必要がある"
            f"（tol_plus={plus!r}, tol_minus={minus!r}）")
    return float(nominal), float(plus), float(minus)


def _attach_part_pmi(doc, shape_tool, dim_tool, root, part, params,
                     datum_prefix=""):
    """XCAFドキュメントの部品ラベルへ意味的PMI・材料・検証特性を付与する。"""
    from OCP.OCP.collections import Sequence_TDF_Label as Seq
    from OCP.TCollection import TCollection_HAsciiString
    from OCP.XCAFDoc import (XCAFDoc_Centroid, XCAFDoc_Datum,
                             XCAFDoc_Dimension, XCAFDoc_DocumentTool,
                             XCAFDoc_GeomTolerance, XCAFDoc_Volume)
    import OCP.XCAFDimTolObjects as X
    from OCP.gp import gp_Pnt

    pmi = params.get("pmi") or {}
    part_type = params.get("part_type")
    face_map = _named_face_map(part, part_type, params.get("holes"),
                               params.get("steps"))
    unwritten = []
    label_cache = {}

    def labels_for(feature):
        if feature not in label_cache:
            label_cache[feature] = [
                shape_tool.AddSubShape(root, f.wrapped)
                for f in face_map.get(feature, [])]
        return label_cache[feature]

    def add_dimension(kind, value, plus, minus, first, second=None):
        label = dim_tool.AddDimension()
        obj = X.XCAFDimTolObjects_DimensionObject()
        obj.SetType(kind)
        obj.SetValue(value)
        # 許容差は上下とも非負の大きさで渡す。書き出し時に下限へ
        # 負の lower_bound が書かれる（CAx-IF 推奨実践どおり）。
        obj.SetUpperTolValue(plus)
        obj.SetLowerTolValue(minus)
        XCAFDoc_Dimension.Set_s(label).SetObject(obj)
        if second is None:
            dim_tool.SetDimension(first, label)
        else:
            dim_tool.SetDimension(first, second, label)

    written_dimensions = 0
    dim_features = _DIM_FEATURES.get(part_type, {})
    dimensions = list(pmi.get("dimensions") or [])
    if pmi.get("thickness") is not None:
        thickness = dict(pmi["thickness"])
        thickness.setdefault("id", "thickness")
        dimensions.append(thickness)
    for entry in dimensions:
        dim_id = entry.get("id")
        pair = dim_features.get(dim_id)
        if part_type == "stepped_shaft" and dim_id == "overall_length":
            continue
        if pair is None:
            unwritten.append({
                "id": f"dimension:{dim_id}",
                "reason": "付着面の対応が無い寸法idのためPMIに書いていない"})
            continue
        nominal, plus, minus = _pmi_tol_values(entry, f"寸法 {dim_id}")
        if pair[0] == "diameter":
            faces = labels_for(pair[1])
            if len(faces) != 1:
                unwritten.append({
                    "id": f"dimension:{dim_id}",
                    "reason": f"付着面 {pair[1]} を特定できない"})
                continue
            add_dimension(
                X.XCAFDimTolObjects_DimensionType_Size_Diameter,
                nominal, plus, minus, faces[0])
        else:
            first = labels_for(pair[1])
            second = labels_for(pair[2])
            if len(first) != 1 or len(second) != 1:
                unwritten.append({
                    "id": f"dimension:{dim_id}",
                    "reason": f"付着面 {pair[1]} / {pair[2]} を特定できない"})
                continue
            add_dimension(
                X.XCAFDimTolObjects_DimensionType_Location_LinearDistance,
                nominal, plus, minus, first[0], second[0])
        written_dimensions += 1

    # シャフト全体長さと段ごとの径・長さ（段5f）。
    # 段径の許容差は ISO 286 の偏差帯で、上限偏差は負になり得る。
    # OCCT へ負の上限許容差を渡すと読み戻し値が壊れる実測のため
    # （値が (基本寸法-下限偏差)/2 になり許容差が消えた）、PMI には
    # 生成径（偏差帯の中点）を値とし、帯の半幅を上下許容差として
    # 書く。寸法の許容限界（基本寸法+下限偏差〜+上限偏差）は同じで、
    # judge.sigil がその形で照合する。
    pmi_steps = pmi.get("steps") or []
    if part_type == "stepped_shaft" and pmi_steps:
        for entry in dimensions:
            if entry.get("id") != "overall_length":
                continue
            first = labels_for("shaft.face0")
            second = labels_for(f"shaft.face{len(pmi_steps)}")
            if len(first) != 1 or len(second) != 1:
                unwritten.append({
                    "id": "dimension:overall_length",
                    "reason": "付着面 shaft.face0 / 最終段境界面を特定できない"})
                continue
            nominal, plus, minus = _pmi_tol_values(entry, "寸法 overall_length")
            add_dimension(
                X.XCAFDimTolObjects_DimensionType_Location_LinearDistance,
                nominal, plus, minus, first[0], second[0])
            written_dimensions += 1
        for index, st in enumerate(pmi_steps):
            sid = st.get("id")
            dia = st.get("diameter_mm") or {}
            nominal = dia.get("nominal")
            upper = dia.get("upper_deviation_mm")
            lower = dia.get("lower_deviation_mm")
            if not (_is_num(nominal) and _is_num(upper) and _is_num(lower)):
                raise ValueError(f"pmi 段 {sid} の径・偏差は数値が必要")
            faces = labels_for(f"shaft:{sid}")
            if len(faces) != 1:
                unwritten.append({
                    "id": f"step_diameter:{sid}",
                    "reason": f"付着面 shaft:{sid} を特定できない"})
            else:
                mid = float(nominal) + (float(upper) + float(lower)) / 2.0
                half = (float(upper) - float(lower)) / 2.0
                add_dimension(
                    X.XCAFDimTolObjects_DimensionType_Size_Diameter,
                    mid, half, half, faces[0])
                written_dimensions += 1
            length = st.get("length_mm") or {}
            nominal_l, plus_l, minus_l = _pmi_tol_values(
                length, f"段長さ {sid}")
            first = labels_for(f"shaft.face{index}")
            second = labels_for(f"shaft.face{index + 1}")
            if len(first) != 1 or len(second) != 1:
                unwritten.append({
                    "id": f"step_length:{sid}",
                    "reason": "段境界面を特定できない"})
            else:
                add_dimension(
                    X.XCAFDimTolObjects_DimensionType_Location_LinearDistance,
                    nominal_l, plus_l, minus_l, first[0], second[0])
                written_dimensions += 1

    for group in pmi.get("holes") or []:
        gid = group.get("id")
        faces = labels_for(f"hole:{gid}")
        centers = group.get("centers_mm") or []
        if len(faces) != len(centers):
            unwritten.append({
                "id": f"hole_diameter:{gid}",
                "reason": "穴の円筒面を宣言中心数だけ特定できない"})
            continue
        nominal, plus, minus = _pmi_tol_values(
            group.get("diameter_mm") or {}, f"穴径 {gid}")
        for label in faces:
            add_dimension(
                X.XCAFDimTolObjects_DimensionType_Size_Diameter,
                nominal, plus, minus, label)
            written_dimensions += 1

    # データム（穴グループは全穴面を持つパターンデータム）。
    # アセンブリでは別部品間の同名データム（例: 両部品の A）が OCCT 8.0.1.1 で
    # 1件に統合される実測のため、datum_prefix（"<instance>:"）で一意化する。
    datum_labels = {}
    written_datums = 0
    for position, entry in enumerate(pmi.get("datums") or [], start=1):
        datum_id = entry.get("id")
        feature = entry.get("feature")
        faces = labels_for(feature)
        if not faces:
            unwritten.append({
                "id": f"datum:{datum_id}",
                "reason": f"付着面 {feature} を特定できない"})
            datum_labels[datum_id] = []
            continue
        # データム宣言1件につきラベル1件。穴グループは全穴面を
        # 付着先に持つパターンデータムとして書く（同じ名前のラベルを
        # 穴ごとに作ると書き出しで1件に潰れる実測）。
        label = dim_tool.AddDatum()
        obj = X.XCAFDimTolObjects_DatumObject()
        obj.SetName(TCollection_HAsciiString(f"{datum_prefix}{datum_id}"))
        obj.SetPosition(position)
        XCAFDoc_Datum.Set_s(label).SetObject(obj)
        seq = Seq()
        for face_label in faces:
            seq.Append(face_label)
        dim_tool.SetDatum(seq, label)
        written_datums += 1
        datum_labels[datum_id] = [label]

    written_geometric = 0
    for entry in pmi.get("geometric_tolerances") or []:
        gid = entry.get("id")
        kind = entry.get("kind")
        occt_kind = _GEOM_KIND_TO_OCCT.get(kind)
        feature = entry.get("feature")
        faces = labels_for(feature)
        if occt_kind is None:
            unwritten.append({
                "id": f"geometric_tolerance:{gid}",
                "reason": f"未対応の幾何公差の種類: {kind}"})
            continue
        if not faces:
            unwritten.append({
                "id": f"geometric_tolerance:{gid}",
                "reason": f"付着面 {feature} を特定できない"})
            continue
        value = entry.get("value_mm")
        if not _is_num(value) or value <= 0:
            raise ValueError(f"pmi 幾何公差 {gid} の value_mm は正の数値が必要")
        for index, face_label in enumerate(faces):
            label = dim_tool.AddGeomTolerance()
            obj = X.XCAFDimTolObjects_GeomToleranceObject()
            obj.SetType(getattr(
                X, f"XCAFDimTolObjects_GeomToleranceType_{occt_kind}"))
            obj.SetValue(float(value))
            obj.SetTypeOfValue(
                X.XCAFDimTolObjects_GeomToleranceTypeValue_Diameter
                if entry.get("zone") == "diameter"
                else X.XCAFDimTolObjects_GeomToleranceTypeValue_None)
            XCAFDoc_GeomTolerance.Set_s(label).SetObject(obj)
            dim_tool.SetGeomTolerance(face_label, label)
            for ref in entry.get("datums") or []:
                refs = datum_labels.get(ref) or []
                if not refs:
                    unwritten.append({
                        "id": f"geometric_tolerance:{gid}",
                        "reason": f"データム {ref} が書けていない"})
                    continue
                # 穴どうしの同軸度など、付着先とデータムの個数がそろう
                # 場合は同じ順番のデータムを参照する。
                chosen = refs[index] if index < len(refs) else refs[0]
                dim_tool.SetDatumToGeomTol(chosen, label)
            written_geometric += 1

    # 材料（名前と密度。密度が未宣言なら書かない。0で代用しない）
    material = pmi.get("material") or {}
    material_written = False
    if material.get("name") and _is_num(material.get("density_g_cm3")):
        material_tool = XCAFDoc_DocumentTool.MaterialTool_s(doc.Main())
        material_tool.SetMaterial(
            root,
            TCollection_HAsciiString(str(material["name"])),
            TCollection_HAsciiString(
                "sheet" if part_type in ("l_bracket", "flat_panel",
                                         "u_channel") else "solid"),
            float(material["density_g_cm3"]),
            TCollection_HAsciiString("density"),
            TCollection_HAsciiString("POSITIVE_RATIO_MEASURE"))
        material_written = True
    elif material.get("name"):
        unwritten.append({
            "id": "material",
            "reason": "密度が未宣言のため材料名・密度をPMIに書いていない"})

    # 検証特性（体積・重心。生成時の測定値を書く）
    XCAFDoc_Volume.Set_s(root, float(part.volume))
    center = part.center()
    XCAFDoc_Centroid.Set_s(root, gp_Pnt(float(center.X), float(center.Y),
                                        float(center.Z)))

    notes = pmi.get("notes") or []
    if notes:
        unwritten.append({
            "id": "notes",
            "reason": "注記自由文はOCCT XDEではSTEPに書けないため書いていない"})
    if pmi.get("graphical"):
        unwritten.append({
            "id": "graphical",
            "reason": "図形PMIは書いていない（意味的PMIのみ）"})

    return {
        "schema": "AP242DIS",
        "written_dimensions": written_dimensions,
        "written_geometric_tolerances": written_geometric,
        "written_datums": written_datums,
        "material_written": material_written,
        "validation_properties_written": True,
        "notes_requested": len(notes),
        "notes_written": 0,
        "graphical_written": False,
        "unwritten": unwritten,
    }


def export_step_pmi(part, path, params):
    """AP242意味的PMI付きSTEPを書き出す。書けなかった項目を記録して返す。"""
    from OCP.IFSelect import IFSelect_ReturnStatus
    from OCP.Interface import Interface_Static
    from OCP.STEPCAFControl import (STEPCAFControl_Controller,
                                    STEPCAFControl_Writer)
    from OCP.STEPControl import STEPControl_StepModelType
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.TDocStd import TDocStd_Document
    from OCP.XCAFApp import XCAFApp_Application
    from OCP.XCAFDoc import XCAFDoc_DocumentTool
    from OCP.XSControl import XSControl_WorkSession

    doc = TDocStd_Document(TCollection_ExtendedString("XmlXCAF"))
    XCAFApp_Application.GetApplication_s().InitDocument(doc)
    shape_tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    dim_tool = XCAFDoc_DocumentTool.DimTolTool_s(doc.Main())
    root = shape_tool.AddShape(part.wrapped, False)
    summary = _attach_part_pmi(doc, shape_tool, dim_tool, root, part, params)

    STEPCAFControl_Controller.Init_s()
    previous_schema = Interface_Static.CVal_s("write.step.schema")
    try:
        Interface_Static.SetCVal_s("write.step.schema", "AP242DIS")
        writer = STEPCAFControl_Writer(XSControl_WorkSession(), False)
        writer.SetDimTolMode(True)
        writer.SetNameMode(True)
        writer.SetMaterialMode(True)
        writer.SetPropsMode(True)
        writer.Transfer(doc, STEPControl_StepModelType.STEPControl_AsIs)
        status = writer.Write(str(path))
    finally:
        if previous_schema:
            Interface_Static.SetCVal_s("write.step.schema", previous_schema)
    if status != IFSelect_ReturnStatus.IFSelect_RetDone:
        raise ValueError(f"AP242 STEP書き出しに失敗した: {path}")
    return summary


def _pmi_face_info(shape):
    """PMI付着面の幾何（平面は法線と面上の点、円筒は半径と軸）。"""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane
    from OCP.TopoDS import TopoDS

    try:
        face = TopoDS.Face(shape)
    except Exception:
        return {"kind": "other"}
    props = GProp_GProps()
    BRepGProp.SurfaceProperties_s(face, props)
    area = round(float(props.Mass()), 6)
    adaptor = BRepAdaptor_Surface(face)
    if adaptor.GetType() == GeomAbs_Plane:
        plane = adaptor.Plane()
        normal = plane.Axis().Direction()
        point = plane.Location()
        return {
            "kind": "plane",
            "normal": [round(normal.X(), 6), round(normal.Y(), 6),
                       round(normal.Z(), 6)],
            "point_mm": [round(point.X(), 6), round(point.Y(), 6),
                         round(point.Z(), 6)],
            "area_mm2": area,
        }
    if adaptor.GetType() == GeomAbs_Cylinder:
        cyl = adaptor.Cylinder()
        axis = cyl.Axis()
        loc, direction = axis.Location(), axis.Direction()
        center = None
        if abs(direction.Z()) > 0.999999:
            s = -loc.Z() / direction.Z()
            center = [round(loc.X() + s * direction.X(), 6),
                      round(loc.Y() + s * direction.Y(), 6)]
        return {
            "kind": "cylinder",
            "radius_mm": round(float(cyl.Radius()), 6),
            "diameter_mm": round(float(cyl.Radius()) * 2.0, 6),
            "axis_location_mm": [round(loc.X(), 6), round(loc.Y(), 6),
                                 round(loc.Z(), 6)],
            "axis_direction": [round(direction.X(), 6),
                               round(direction.Y(), 6),
                               round(direction.Z(), 6)],
            "center_mm": center,
            "area_mm2": area,
        }
    return {"kind": "other", "area_mm2": area}


def _step_text_pmi(path):
    """STEPテキストから FILE_SCHEMA と TOLERANCE_VALUE を別経路で読む。

    許容差の符号は OCCT 読み戻しでは落ちるため、テキストの
    lower_bound / upper_bound をそのまま返す（判定は judge.sigil）。
    """
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    schema = None
    match = re.search(r"FILE_SCHEMA\(\(\s*'([^']+)'", text)
    if match:
        schema = match.group(1).strip()
    measures = {}
    for m in re.finditer(
            r"#(\d+)\s*=\s*MEASURE_WITH_UNIT\(\s*(-?[\d.]+(?:[Ee][+-]?\d+)?)\s*,",
            text):
        measures[int(m.group(1))] = float(m.group(2))
    tolerance_values = []
    for m in re.finditer(r"TOLERANCE_VALUE\(#(\d+),#(\d+)\)", text):
        lower_id, upper_id = int(m.group(1)), int(m.group(2))
        tolerance_values.append({
            "lower_bound": measures.get(lower_id),
            "upper_bound": measures.get(upper_id),
        })
    return {
        "file_schema": schema,
        "tolerance_values_text": tolerance_values,
        "graphical_counts": {
            "DRAUGHTING_MODEL": text.count("DRAUGHTING_MODEL"),
            "TESSELLATED_ANNOTATION_OCCURRENCE":
                text.count("TESSELLATED_ANNOTATION_OCCURRENCE"),
        },
    }


def read_pmi(path):
    """STEPの意味的PMIを GDT モードで読み戻し、項目をそのまま返す。"""
    from OCP.IFSelect import IFSelect_ReturnStatus
    from OCP.OCP.collections import Sequence_TDF_Label as Seq
    from OCP.STEPCAFControl import STEPCAFControl_Reader
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.TDocStd import TDocStd_Document
    from OCP.XCAFApp import XCAFApp_Application
    from OCP.XCAFDoc import (XCAFDoc_Centroid, XCAFDoc_Datum,
                             XCAFDoc_Dimension, XCAFDoc_DocumentTool,
                             XCAFDoc_GeomTolerance, XCAFDoc_Material,
                             XCAFDoc_Volume)

    result = _step_text_pmi(path)
    if not str(result.get("file_schema") or "").startswith("AP242"):
        # AP214等ではGDTモード読み戻しを行わない（PMIが無く、OCCTの
        # 読み戻しが落ちる実測がある）。スキーマはテキストで返し、
        # pmi宣言仕様では判定側が pmi_schema 不合格にする。
        result["read_ok"] = False
        result["dimensions"] = []
        result["geometric_tolerances"] = []
        result["datums"] = []
        result["materials"] = []
        result["validation_properties"] = {
            "volume_mm3": None, "centroid_mm": None}
        result["notes_count"] = 0
        return result
    doc = TDocStd_Document(TCollection_ExtendedString("XmlXCAF"))
    XCAFApp_Application.GetApplication_s().InitDocument(doc)
    reader = STEPCAFControl_Reader()
    reader.SetGDTMode(True)
    reader.SetNameMode(True)
    reader.SetMatMode(True)
    reader.SetPropsMode(True)
    ok = reader.ReadFile(str(path)) == IFSelect_ReturnStatus.IFSelect_RetDone \
        and reader.Transfer(doc)
    result["read_ok"] = bool(ok)
    result["dimensions"] = []
    result["geometric_tolerances"] = []
    result["datums"] = []
    result["materials"] = []
    result["validation_properties"] = {
        "volume_mm3": None, "centroid_mm": None}
    result["notes_count"] = 0
    if not ok:
        return result

    dim_tool = XCAFDoc_DocumentTool.DimTolTool_s(doc.Main())
    shape_tool = dim_tool.ShapeTool()

    def ref_faces(label):
        first, second = Seq(), Seq()
        dim_tool.GetRefShapeLabel_s(label, first, second)
        return (
            [_pmi_face_info(shape_tool.GetShape_s(first.Value(i)))
             for i in range(1, first.Length() + 1)],
            [_pmi_face_info(shape_tool.GetShape_s(second.Value(i)))
             for i in range(1, second.Length() + 1)],
        )

    dim_types = {
        "XCAFDimTolObjects_DimensionType_Location_LinearDistance":
            "linear_distance",
        "XCAFDimTolObjects_DimensionType_Size_Diameter": "diameter",
        "XCAFDimTolObjects_DimensionType_Size_Thickness": "thickness",
    }
    seq = Seq()
    dim_tool.GetDimensionLabels(seq)
    for i in range(1, seq.Length() + 1):
        label = seq.Value(i)
        obj = XCAFDoc_Dimension.Set_s(label).GetObject()
        first, second = ref_faces(label)
        raw_type = obj.GetType().name
        result["dimensions"].append({
            "type": dim_types.get(raw_type, raw_type),
            "value_mm": round(float(obj.GetValue()), 6),
            "tol_plus_mm": round(float(obj.GetUpperTolValue()), 6),
            "tol_minus_mm": round(float(obj.GetLowerTolValue()), 6),
            "first": first,
            "second": second,
        })

    seq = Seq()
    dim_tool.GetGeomToleranceLabels(seq)
    for i in range(1, seq.Length() + 1):
        label = seq.Value(i)
        obj = XCAFDoc_GeomTolerance.Set_s(label).GetObject()
        first, _second = ref_faces(label)
        datum_seq = Seq()
        dim_tool.GetDatumOfTolerLabels_s(label, datum_seq)
        datum_names = [
            XCAFDoc_Datum.Set_s(datum_seq.Value(j)).GetObject()
            .GetName().ToCString()
            for j in range(1, datum_seq.Length() + 1)]
        raw_kind = obj.GetType().name.replace(
            "XCAFDimTolObjects_GeomToleranceType_", "")
        zone = obj.GetTypeOfValue().name.replace(
            "XCAFDimTolObjects_GeomToleranceTypeValue_", "")
        result["geometric_tolerances"].append({
            "kind": _GEOM_OCCT_TO_KIND.get(raw_kind, raw_kind),
            "value_mm": round(float(obj.GetValue()), 6),
            "zone": "diameter" if zone == "Diameter" else "none",
            "datums": datum_names,
            "target": first,
        })

    # データムは参照ごとにラベルが増えるため、名前と付着面でまとめる。
    seen_datums = set()
    seq = Seq()
    dim_tool.GetDatumLabels(seq)
    for i in range(1, seq.Length() + 1):
        label = seq.Value(i)
        first, _second = ref_faces(label)
        entry = {
            "name": XCAFDoc_Datum.Set_s(label).GetObject()
            .GetName().ToCString(),
            "target": first,
        }
        key = json.dumps(entry, sort_keys=True)
        if key in seen_datums:
            continue
        seen_datums.add(key)
        result["datums"].append(entry)

    material_tool = XCAFDoc_DocumentTool.MaterialTool_s(doc.Main())
    seq = Seq()
    material_tool.GetMaterialLabels(seq)
    for i in range(1, seq.Length() + 1):
        attr = XCAFDoc_Material()
        if seq.Value(i).FindAttribute(XCAFDoc_Material.GetID_s(), attr):
            result["materials"].append({
                "name": attr.GetName().ToCString(),
                "density_g_cm3": round(float(attr.GetDensity()), 6),
                "density_type": attr.GetDensValType().ToCString(),
            })

    free_shapes = Seq()
    shape_tool.GetFreeShapes(free_shapes)
    for i in range(1, free_shapes.Length() + 1):
        label = free_shapes.Value(i)
        volume = XCAFDoc_Volume()
        if label.FindAttribute(XCAFDoc_Volume.GetID_s(), volume):
            result["validation_properties"]["volume_mm3"] = round(
                float(volume.Get()), 6)
        centroid = XCAFDoc_Centroid()
        if label.FindAttribute(XCAFDoc_Centroid.GetID_s(), centroid):
            point = centroid.Get()
            result["validation_properties"]["centroid_mm"] = [
                round(point.X(), 6), round(point.Y(), 6),
                round(point.Z(), 6)]

    notes_tool = XCAFDoc_DocumentTool.NotesTool_s(doc.Main())
    result["notes_count"] = int(notes_tool.NbNotes())
    return result


def flat_pattern(p):
    """展開寸法と曲げ線位置（docstring の近似式）。"""
    if p.get("part_type", "l_bracket") == "flat_panel":
        return p["width_mm"], []
    width, height, t = p["width_mm"], p["height_mm"], p["thickness_mm"]
    r = p.get("bend_radius_mm", 0) or 0
    if bend_note(p) is not None:
        r = 0
    if p.get("part_type", "l_bracket") == "u_channel":
        # 段6a: 壁 a の自由端から壁 b の自由端までの展開（曲げ2か所）。
        # 各曲げで 2*(R+t) を引き曲げ代 A を足す。鋭角（R=0）は壁を外側高さ
        # 全体で測り、底板は width-2t（L字の鋭角近似と同じ規約）。
        if r > 0:
            k_factor = p.get("k_factor", 0.5)
            if k_factor is None:
                raise ValueError("k_factor が解決できていないため展開幅を計算できない")
            allowance = math.pi / 2 * (r + k_factor * t)
            s1 = height - (r + t)
            flat_width = width + 2 * height - 4 * (r + t) + 2 * allowance
            s2 = s1 + allowance
            s3 = s2 + width - 2 * (r + t)
            return flat_width, [s1, s2, s3, s3 + allowance]
        return width + 2 * height - 2 * t, [height, height + width - 2 * t]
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
    y_off = 0.0
    if p.get("part_type", "l_bracket") == "u_channel":
        # 底板の穴は、底板の始まり（壁 a の内面＝y=t、曲げ接線 y=R+t）が
        # 展開上の位置に写る分だけ y をずらして書く（段6a）。
        r_eff = p.get("bend_radius_mm", 0) or 0
        if bend_note(p) is not None:
            r_eff = 0
        t_eff = p["thickness_mm"]
        y_off = (bend_lines[1] - (r_eff + t_eff)) if r_eff > 0 \
            else (p["height_mm"] - t_eff)
    for h in p.get("holes", []):
        for x, y in h.get("centers_mm", []):
            msp.add_circle((x, y + y_off), h["diameter_mm"] / 2.0)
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
                           params.get("part_type"), params.get("holes"),
                           params.get("steps")),
        "bend_note": bend_note(params),
        "files": [],
        "readback": None,
        "readback_error": None,
        "dxf_readback": None,
        "dxf_error": None,
        "pmi_write": None,
        "pmi_readback": None,
        "pmi_error": None,
    }
    step_path = None
    dxf_path = None
    for o in outputs:
        path = Path(o["path"])
        path.parent.mkdir(parents=True, exist_ok=True)
        if o["format"] == "step":
            if params.get("pmi") is not None:
                # PMI宣言仕様だけAP242（ADR 0006 未決定事項3の決定）
                result["pmi_write"] = quiet(export_step_pmi, part, path, params)
            else:
                quiet(export_step, part, str(path))
            step_path = path
        elif o["format"] == "dxf":
            if params.get("part_type") in ("round_flange", "stepped_shaft",
                                         "spacer"):
                result["dxf_error"] = "切削型にDXF（板金展開輪郭）は対象外のため書き出していない"
                continue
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
                             params.get("part_type"), params.get("holes"),
                             params.get("steps"))
            # 壊れた STEP は例外にならず空形状で返ることがある（実測）。
            if measured["solid_count"] == 0 or measured["face_count"] == 0:
                result["readback_error"] = "STEP読み戻しで形状が得られなかった（空形状）"
            else:
                result["readback"] = measured
        except Exception as e:
            result["readback_error"] = f"{type(e).__name__}: {e}"
        try:
            result["pmi_readback"] = quiet(read_pmi, step_path)
        except Exception as e:
            result["pmi_error"] = f"{type(e).__name__}: {e}"
    json.dump(result, sys.stdout, ensure_ascii=False)
    sys.stdout.write("\n")
    return 0


def cmd_measure(step_path, keepout_box=None, part_type=None, hole_groups=None,
                steps=None):
    from build123d import import_step

    try:
        shape = quiet(import_step, str(step_path))
        measured = quiet(measure, shape, keepout_box, part_type, hole_groups,
                         steps)
        # 壊れた STEP は例外にならず空形状で返ることがある（実測）。
        if measured["solid_count"] == 0 or measured["face_count"] == 0:
            return fail("STEP読み戻し失敗: 形状が得られなかった（空形状）")
    except Exception as e:
        return fail(f"STEP読み戻し失敗: {type(e).__name__}: {e}")
    try:
        pmi_readback = quiet(read_pmi, step_path)
        pmi_error = None
    except Exception as e:
        pmi_readback = None
        pmi_error = f"{type(e).__name__}: {e}"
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
        "pmi_write": None,
        "pmi_readback": pmi_readback,
        "pmi_error": pmi_error,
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


def gap_geometry(shank, hole, bolt_transform, part_transform):
    """ローカル円筒面の実測値を配置後の共通座標で比較する。"""
    def endpoints(face, transform):
        x, y = face["axis_location_mm"][:2]
        matrix, translation = transform
        return [[sum(a * b for a, b in zip(row, (x, y, face[key]))) + t
                 for row, t in zip(matrix, translation)]
                for key in ("z_min_mm", "z_max_mm")]

    start, end = endpoints(shank, bolt_transform)
    low, high = endpoints(hole, part_transform)
    # 方向を小数6桁に丸めると微小な傾きが消えるため、回転行列の列を直接使う。
    axis = [row[2] for row in bolt_transform[0]]
    other = [row[2] for row in part_transform[0]]
    chord = min(math.dist(axis, other), math.dist(axis, [-v for v in other]))
    angle = math.degrees(2 * math.asin(chord / 2))

    def project(point):
        return sum((point[i] - start[i]) * axis[i] for i in range(3))

    near, far = sorted((project(low), project(high)))
    overlap = min(project(end), far) - max(0, near)
    offset = math.dist(low, [start[i] + project(low) * axis[i] for i in range(3)])
    return {"shank_radius_mm": shank["radius_mm"], "hole_radius_mm": hole["radius_mm"],
            "axis_distance_mm": offset, "axis_angle_deg": angle,
            "overlap_mm": overlap, "gap_mm": hole["radius_mm"] - shank["radius_mm"] - offset}


def constraint_measure(constraint, shapes, transforms, cylinders=None):
    kind = constraint.get("kind")
    result = {
        "id": constraint.get("id"),
        "kind": kind,
        "a": constraint.get("a"),
        "b": constraint.get("b"),
    }
    if kind == "fastener_gap":
        bolt, part = constraint["a"], constraint["b"]["instance"]
        center = constraint["b"]["center_mm"]
        declared, faces = cylinders[part]
        center_tol_mm = 1e-6
        holes = [f for f in faces if not f["outer"]
                 and abs(f["axis_direction"][2]) == 1
                 and math.dist(f["axis_location_mm"][:2], center) <= center_tol_mm]
        result["hole_declared"] = any(
            math.dist(xy, center) <= center_tol_mm for xy in declared)
        if len(holes) == 1:
            result.update(gap_geometry(cylinders[bolt], holes[0],
                                       transforms[bolt], transforms[part]))
        return result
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


def export_assembly_ap242(compound, path):
    """段5eと同じく、スキーマ設定後に writer を生成する。"""
    from build123d import Unit
    from build123d.exporters3d import _create_xde
    from OCP.IFSelect import IFSelect_ReturnStatus
    from OCP.Interface import Interface_Static
    from OCP.STEPCAFControl import STEPCAFControl_Controller, STEPCAFControl_Writer
    from OCP.STEPControl import STEPControl_StepModelType
    from OCP.XSControl import XSControl_WorkSession

    doc = _create_xde(compound, Unit.MM, auto_naming=True)
    STEPCAFControl_Controller.Init_s()
    previous = Interface_Static.CVal_s("write.step.schema")
    try:
        if not Interface_Static.SetCVal_s("write.step.schema", "AP242DIS"):
            raise ValueError("AP242DIS を設定できない")
        writer = STEPCAFControl_Writer(XSControl_WorkSession(), False)
        writer.SetNameMode(True)
        if not writer.Transfer(doc, STEPControl_StepModelType.STEPControl_AsIs):
            raise ValueError("アセンブリのSTEP変換に失敗")
        if writer.Write(str(path)) != IFSelect_ReturnStatus.IFSelect_RetDone:
            raise ValueError("アセンブリのAP242書き出しに失敗")
    finally:
        Interface_Static.SetCVal_s("write.step.schema", previous)


def read_assembly_components(back):
    """参照は製品名から、配置は読み戻した実形状の Location から採る。"""
    components = []
    for child in back.children:
        if not child.label.startswith("sumitsubo_"):
            raise ValueError(f"部品参照ラベルが無い: {child.label}")
        name, ref = json.loads(bytes.fromhex(child.label.removeprefix("sumitsubo_")))
        trsf = child.wrapped.Location().Transformation()
        q = trsf.GetRotation()
        components.append({"instance": name, "spec": ref,
                           "translation_mm": list(trsf.TranslationPart().Coord()),
                           "quaternion": [q.X(), q.Y(), q.Z(), q.W()]})
    return components


FASTENER_LABEL_PREFIX = "sumitsubo_f_"


def read_fastener_components(children):
    """段6e。締結部品は製品名の宣言（規格・呼び・出典・占有形状）と、
    読み戻した実形状の配置・局所座標の体積と外形から採る。"""
    from OCP.TopLoc import TopLoc_Location
    from build123d import Shape

    components = []
    for child in children:
        name, reference = json.loads(bytes.fromhex(child.label.removeprefix(FASTENER_LABEL_PREFIX)))
        trsf = child.wrapped.Location().Transformation()
        q = trsf.GetRotation()
        local = Shape.cast(child.wrapped.Located(TopLoc_Location()))
        measured = basic_measure(local)
        components.append({
            "instance": name, "fastener": reference,
            "translation_mm": list(trsf.TranslationPart().Coord()),
            "quaternion": [q.X(), q.Y(), q.Z(), q.W()],
            "solid_count": measured["solid_count"],
            "volume_mm3": measured["volume_mm3"],
            "bbox_size_mm": measured["bbox_size_mm"],
            "bbox_min_mm": measured["bbox_min_mm"],
            "bbox_max_mm": measured["bbox_max_mm"],
            "is_valid": measured["is_valid"],
        })
    return components


def _fastener_faces(shape, kind):
    """局所形状から寸法ごとの付着面を求める。読み戻し時も寸法値や列挙順に依存しない。"""
    from build123d import GeomType

    planes = sorted(shape.faces().filter_by(GeomType.PLANE), key=lambda f: f.center().Z)
    cylinders = shape.faces().filter_by(GeomType.CYLINDER)
    if len(cylinders) != 2:
        # 頭部径と軸径が同じ場合、融合後に境界面が残らない。
        return {}
    if kind == "bolt" and len(planes) == 3:
        tip, shoulder, top = planes
        shank, head = sorted(cylinders, key=lambda f: f.center().Z)
        return {"head_diameter_mm": (head,), "head_height_mm": (shoulder, top),
                "shank_diameter_mm": (shank,), "shank_length_mm": (tip, shoulder)}
    if kind in ("nut", "washer") and len(planes) == 2:
        inner, outer = sorted(cylinders, key=lambda f: f.radius)
        return {"outer_diameter_mm": (outer,), "inner_diameter_mm": (inner,),
                "thickness_mm": tuple(planes)}
    return {}


def _attach_fastener_pmi(shape_tool, dim_tool, proto, shape, occupied):
    import OCP.XCAFDimTolObjects as X
    from OCP.XCAFDoc import XCAFDoc_Dimension

    for key, faces in _fastener_faces(shape, occupied["kind"]).items():
        refs = [shape_tool.AddSubShape(proto, f.wrapped) for f in faces]
        obj = X.XCAFDimTolObjects_DimensionObject()
        obj.SetType(X.XCAFDimTolObjects_DimensionType_Size_Diameter if len(refs) == 1
                    else X.XCAFDimTolObjects_DimensionType_Location_LinearDistance)
        obj.SetValue(float(occupied[key]))
        label = dim_tool.AddDimension()
        XCAFDoc_Dimension.Set_s(label).SetObject(obj)
        dim_tool.SetDimension(*refs, label)


def export_assembly_ap242_with_pmi(assembly_name, part_entries,
                                   external_entries, fastener_entries, path,
                                   fastener_pmi=None):
    """段6j・6k。内部品の意味的PMI・材料・検証特性、締結部品の寸法PMIを宣言に応じて付与する。

    OCCT 8.0.1.1 では同一STEP内の別部品間で同名データム（例: 両部品の A）が
    1件に統合される実測のため、データム名は "<instance>:<datum_id>" で一意化する。
    """
    from OCP.IFSelect import IFSelect_ReturnStatus
    from OCP.Interface import Interface_Static
    from OCP.STEPCAFControl import (STEPCAFControl_Controller,
                                    STEPCAFControl_Writer)
    from OCP.STEPControl import STEPControl_StepModelType
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.TDataStd import TDataStd_Name
    from OCP.TDocStd import TDocStd_Document
    from OCP.XCAFApp import XCAFApp_Application
    from OCP.XCAFDoc import XCAFDoc_DocumentTool
    from OCP.XSControl import XSControl_WorkSession

    doc = TDocStd_Document(TCollection_ExtendedString("XmlXCAF"))
    XCAFApp_Application.GetApplication_s().InitDocument(doc)
    shape_tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    dim_tool = XCAFDoc_DocumentTool.DimTolTool_s(doc.Main())

    asm_label = shape_tool.NewShape()
    TDataStd_Name.Set_s(asm_label, TCollection_ExtendedString(assembly_name))

    write_summary = {}
    for inst, label_name, local_shape, location, params in part_entries:
        proto = shape_tool.AddShape(local_shape.wrapped, False)
        TDataStd_Name.Set_s(proto, TCollection_ExtendedString(label_name))
        comp = shape_tool.AddComponent(asm_label, proto, location)
        TDataStd_Name.Set_s(comp, TCollection_ExtendedString(label_name))
        if params is None:
            continue
        write_summary[inst] = _attach_part_pmi(
            doc, shape_tool, dim_tool, proto, local_shape, params,
            datum_prefix=f"{inst}:")

    for inst, label_name, local_compound, location in (
            list(external_entries) + list(fastener_entries)):
        proto = shape_tool.AddShape(local_compound.wrapped, False)
        TDataStd_Name.Set_s(proto, TCollection_ExtendedString(label_name))
        comp = shape_tool.AddComponent(asm_label, proto, location)
        TDataStd_Name.Set_s(comp, TCollection_ExtendedString(label_name))

        if fastener_pmi and inst in fastener_pmi:
            _attach_fastener_pmi(shape_tool, dim_tool, proto, local_compound,
                                 fastener_pmi[inst])

    shape_tool.UpdateAssemblies()

    STEPCAFControl_Controller.Init_s()
    previous = Interface_Static.CVal_s("write.step.schema")
    try:
        if not Interface_Static.SetCVal_s("write.step.schema", "AP242DIS"):
            raise ValueError("AP242DIS を設定できない")
        writer = STEPCAFControl_Writer(XSControl_WorkSession(), False)
        writer.SetDimTolMode(True)
        writer.SetNameMode(True)
        writer.SetMaterialMode(True)
        writer.SetPropsMode(True)
        if not writer.Transfer(doc, STEPControl_StepModelType.STEPControl_AsIs):
            raise ValueError("アセンブリ（内部品PMI付き）のSTEP変換に失敗")
        if writer.Write(str(path)) != IFSelect_ReturnStatus.IFSelect_RetDone:
            raise ValueError("アセンブリ（内部品PMI付き）のAP242書き出しに失敗")
    finally:
        if previous:
            Interface_Static.SetCVal_s("write.step.schema", previous)
    return write_summary


def read_assembly_part_pmi(path, part_params_by_instance, fastener_kinds=None):
    """段6j・6k。内部品と締結部品のPMIを所属インスタンスごとに読み戻す。"""
    from build123d import Shape
    from OCP.IFSelect import IFSelect_ReturnStatus
    from OCP.OCP.collections import Sequence_TDF_Label as Seq
    from OCP.STEPCAFControl import STEPCAFControl_Reader
    from OCP.TCollection import (TCollection_AsciiString,
                                 TCollection_ExtendedString)
    from OCP.TDataStd import TDataStd_Name, TDataStd_TreeNode
    from OCP.TDF import TDF_AttributeIterator, TDF_Label, TDF_Tool
    from OCP.TDocStd import TDocStd_Document
    from OCP.XCAFApp import XCAFApp_Application
    from OCP.XCAFDoc import (XCAFDoc_Centroid, XCAFDoc_Datum,
                             XCAFDoc_Dimension, XCAFDoc_DocumentTool,
                             XCAFDoc_GeomTolerance, XCAFDoc_Material,
                             XCAFDoc_Volume)

    result = _step_text_pmi(path)
    result["read_ok"] = False
    result["parts"] = []
    result["unassigned"] = {
        "dimensions": 0, "geometric_tolerances": 0, "datums": 0}
    result["notes_count"] = 0
    if not str(result.get("file_schema") or "").startswith("AP242"):
        return result

    doc = TDocStd_Document(TCollection_ExtendedString("XmlXCAF"))
    XCAFApp_Application.GetApplication_s().InitDocument(doc)
    reader = STEPCAFControl_Reader()
    reader.SetGDTMode(True)
    reader.SetNameMode(True)
    reader.SetMatMode(True)
    reader.SetPropsMode(True)
    ok = (reader.ReadFile(str(path)) == IFSelect_ReturnStatus.IFSelect_RetDone
          and reader.Transfer(doc))
    result["read_ok"] = bool(ok)
    if not ok:
        return result

    dim_tool = XCAFDoc_DocumentTool.DimTolTool_s(doc.Main())
    shape_tool = dim_tool.ShapeTool()

    def label_name(lbl):
        if lbl.IsNull():
            return ""
        n = TDataStd_Name()
        if lbl.FindAttribute(TDataStd_Name.GetID_s(), n):
            return TCollection_AsciiString(n.Get()).ToCString()
        return ""

    def entry_str(lbl):
        s = TCollection_AsciiString()
        TDF_Tool.Entry_s(lbl, s)
        return s.ToCString()

    def decode_part_instance(name):
        if not name.startswith("sumitsubo_") or name.startswith(FASTENER_LABEL_PREFIX):
            return None
        try:
            inst, ref = json.loads(bytes.fromhex(name.removeprefix("sumitsubo_")))
        except Exception:
            return None
        if ref is None:
            return None
        return inst

    fastener_faces = {}
    if fastener_kinds:
        result["fasteners"] = {}
    proto_to_inst = {}
    parts_map = {}
    seen_datums = {}
    free = Seq()
    shape_tool.GetFreeShapes(free)
    for fi in range(1, free.Length() + 1):
        comps = Seq()
        if not shape_tool.GetComponents_s(free.Value(fi), comps, False):
            continue
        for ci in range(1, comps.Length() + 1):
            comp = comps.Value(ci)
            ref = TDF_Label()
            if not shape_tool.GetReferredShape_s(comp, ref):
                continue
            name = label_name(ref)
            if fastener_kinds and name.startswith(FASTENER_LABEL_PREFIX):
                inst, _ = json.loads(bytes.fromhex(name.removeprefix(FASTENER_LABEL_PREFIX)))
                if inst in fastener_kinds:
                    proto_to_inst[entry_str(ref)] = inst
                    shape = Shape.cast(shape_tool.GetShape_s(ref))
                    fastener_faces[inst] = _fastener_faces(shape, fastener_kinds[inst])
                    result["fasteners"][inst] = {}
                continue
            # 段6k単独では内部品に検証特性を付与していないため、属性を参照しない。
            if part_params_by_instance is None:
                continue
            inst = decode_part_instance(name)
            if inst is None:
                continue
            proto_to_inst[entry_str(ref)] = inst
            if inst in parts_map:
                continue
            local_shape = Shape.cast(shape_tool.GetShape_s(ref))
            prm = part_params_by_instance.get(inst) or {}
            local_measured = measure(
                local_shape,
                part_type=prm.get("part_type"),
                hole_groups=prm.get("holes"),
                steps=prm.get("steps"),
            )
            materials = []
            it = TDF_AttributeIterator(ref)
            while it.More():
                attr_node = it.Value()
                if isinstance(attr_node, TDataStd_TreeNode) and attr_node.Father() is not None:
                    mat_attr = XCAFDoc_Material()
                    if attr_node.Father().Label().FindAttribute(
                            XCAFDoc_Material.GetID_s(), mat_attr):
                        materials.append({
                            "name": mat_attr.GetName().ToCString(),
                            "density_g_cm3": round(float(mat_attr.GetDensity()), 6),
                            "density_type": mat_attr.GetDensValType().ToCString(),
                        })
                it.Next()
            vp = {"volume_mm3": None, "centroid_mm": None}
            vol_attr = XCAFDoc_Volume()
            if ref.FindAttribute(XCAFDoc_Volume.GetID_s(), vol_attr):
                vp["volume_mm3"] = round(float(vol_attr.Get()), 6)
            cen_attr = XCAFDoc_Centroid()
            if ref.FindAttribute(XCAFDoc_Centroid.GetID_s(), cen_attr):
                pt = cen_attr.Get()
                vp["centroid_mm"] = [
                    round(pt.X(), 6), round(pt.Y(), 6), round(pt.Z(), 6)]
            parts_map[inst] = {
                "instance": inst,
                "volume_mm3": local_measured["volume_mm3"],
                "centroid_mm": local_measured["centroid_mm"],
                "named_features": local_measured.get("named_features") or [],
                "dimensions": [],
                "geometric_tolerances": [],
                "datums": [],
                "materials": materials,
                "validation_properties": vp,
            }
            seen_datums[inst] = set()

    def owner_of(lbl):
        e = entry_str(lbl)
        for pe, inst in proto_to_inst.items():
            if e == pe or e.startswith(pe + ":"):
                return inst
        return None

    def single_owner(first, second):
        owners = set()
        for j in range(1, first.Length() + 1):
            owners.add(owner_of(first.Value(j)))
        for j in range(1, second.Length() + 1):
            owners.add(owner_of(second.Value(j)))
        if len(owners) == 1:
            only = next(iter(owners))
            if only in parts_map:
                return only
        return None

    def strip_datum_prefix(raw_name, inst):
        prefix = f"{inst}:"
        if raw_name.startswith(prefix):
            return raw_name[len(prefix):]
        return raw_name

    def ref_faces_and_owner(label):
        first, second = Seq(), Seq()
        dim_tool.GetRefShapeLabel_s(label, first, second)
        owner = single_owner(first, second)
        return (
            owner,
            [_pmi_face_info(shape_tool.GetShape_s(first.Value(i)))
             for i in range(1, first.Length() + 1)],
            [_pmi_face_info(shape_tool.GetShape_s(second.Value(i)))
             for i in range(1, second.Length() + 1)],
        )

    dim_types = {
        "XCAFDimTolObjects_DimensionType_Location_LinearDistance":
            "linear_distance",
        "XCAFDimTolObjects_DimensionType_Size_Diameter": "diameter",
        "XCAFDimTolObjects_DimensionType_Size_Thickness": "thickness",
    }
    seq = Seq()
    dim_tool.GetDimensionLabels(seq)
    for i in range(1, seq.Length() + 1):
        label = seq.Value(i)
        obj = XCAFDoc_Dimension.Set_s(label).GetObject()
        if fastener_kinds:
            a, b = Seq(), Seq()
            dim_tool.GetRefShapeLabel_s(label, a, b)
            inst = owner_of(a.Value(1)) if a.Length() == 1 else None
            if inst in fastener_faces:
                dims = result["fasteners"][inst]
                refs = [shape_tool.GetShape_s(seq_ref.Value(1))
                        for seq_ref in (a, b) if seq_ref.Length() == 1]
                kind = dim_types.get(obj.GetType().name)
                for key, faces in fastener_faces[inst].items():
                    expected = "diameter" if len(faces) == 1 else "linear_distance"
                    if (kind == expected and b.Length() == len(faces) - 1
                            and (not b.Length() or owner_of(b.Value(1)) == inst)
                            and all(any(r.IsSame(f.wrapped) for r in refs) for f in faces)):
                        dims[key] = float(obj.GetValue()) if key not in dims else None
                        break
                else:
                    result["unassigned"]["dimensions"] += 1
                continue
        owner, first, second = ref_faces_and_owner(label)
        if owner is None:
            result["unassigned"]["dimensions"] += 1
            continue
        raw_type = obj.GetType().name
        parts_map[owner]["dimensions"].append({
            "type": dim_types.get(raw_type, raw_type),
            "value_mm": round(float(obj.GetValue()), 6),
            "tol_plus_mm": round(float(obj.GetUpperTolValue()), 6),
            "tol_minus_mm": round(float(obj.GetLowerTolValue()), 6),
            "first": first,
            "second": second,
        })

    seq = Seq()
    dim_tool.GetGeomToleranceLabels(seq)
    for i in range(1, seq.Length() + 1):
        label = seq.Value(i)
        obj = XCAFDoc_GeomTolerance.Set_s(label).GetObject()
        owner, first, _second = ref_faces_and_owner(label)
        if owner is None:
            result["unassigned"]["geometric_tolerances"] += 1
            continue
        datum_seq = Seq()
        dim_tool.GetDatumOfTolerLabels_s(label, datum_seq)
        datum_names = [
            strip_datum_prefix(
                XCAFDoc_Datum.Set_s(datum_seq.Value(j)).GetObject()
                .GetName().ToCString(), owner)
            for j in range(1, datum_seq.Length() + 1)]
        raw_kind = obj.GetType().name.replace(
            "XCAFDimTolObjects_GeomToleranceType_", "")
        zone = obj.GetTypeOfValue().name.replace(
            "XCAFDimTolObjects_GeomToleranceTypeValue_", "")
        parts_map[owner]["geometric_tolerances"].append({
            "kind": _GEOM_OCCT_TO_KIND.get(raw_kind, raw_kind),
            "value_mm": round(float(obj.GetValue()), 6),
            "zone": "diameter" if zone == "Diameter" else "none",
            "datums": datum_names,
            "target": first,
        })

    seq = Seq()
    dim_tool.GetDatumLabels(seq)
    for i in range(1, seq.Length() + 1):
        label = seq.Value(i)
        owner, first, _second = ref_faces_and_owner(label)
        if owner is None:
            result["unassigned"]["datums"] += 1
            continue
        raw_name = (XCAFDoc_Datum.Set_s(label).GetObject()
                    .GetName().ToCString())
        entry = {
            "name": strip_datum_prefix(raw_name, owner),
            "target": first,
        }
        key = json.dumps(entry, sort_keys=True)
        if key in seen_datums[owner]:
            continue
        seen_datums[owner].add(key)
        parts_map[owner]["datums"].append(entry)

    notes_tool = XCAFDoc_DocumentTool.NotesTool_s(doc.Main())
    result["notes_count"] = int(notes_tool.NbNotes())
    result["parts"] = [parts_map[k] for k in sorted(parts_map)]
    return result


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

    from build123d import (Box, Compound, Cylinder, Pos, export_step,
                           export_stl, import_step)

    shapes = {}
    transforms = {}
    kinds = {}
    children = []
    fastener_children = []
    fastener_ap242 = (isinstance(req.get("ap242"), dict)
                      and req["ap242"].get("fasteners") is True)
    part_pmi_ap242 = (isinstance(req.get("ap242"), dict)
                      and req["ap242"].get("part_pmi") is True)
    fastener_pmi = (fastener_ap242 and req["ap242"].get("fastener_pmi") is True)
    occupied_pmi = {}
    part_entries = []
    external_entries = []
    fastener_entries = []
    part_params = {}
    cylinders = {}
    occupied_sizes = {}
    gap_targets = set()
    for c in req.get("constraints", []) or []:
        if c.get("kind") == "fastener_gap":
            gap_targets.update((c["a"], c["b"]["instance"]))
    for inst in instances:
        name = inst.get("instance")
        kind = inst.get("kind")
        if not isinstance(name, str) or not name or name in shapes:
            raise ValueError(f"インスタンス名が不正か重複: {name!r}")
        local_part_shape = None
        local_external_compound = None
        if kind == "part":
            params = inst.get("params") or {}
            validate_params(params)
            shape = quiet(build, params)
            local_part_shape = shape
            part_params[name] = params
            if name in gap_targets:
                centers = [xy for group in (params.get("holes") or [])
                           for xy in (group.get("centers_mm") or [])]
                cylinders[name] = (centers, measure(shape)["cylindrical_faces"])
        elif kind == "external_step":
            step_path = inst.get("step_path")
            if not step_path:
                raise ValueError(f"external_step の step_path が無い: {name}")
            shape = quiet(import_step, str(step_path))
            if len(shape.solids()) == 0:
                raise ValueError(f"外部STEPから形状が得られなかった: {name}")
            local_external_compound = Compound([shape])
        elif kind == "fastener":
            # 配置前の局所座標で占有形状の寸法を測る。
            occ = inst.get("occupied") or {}
            if occ.get("kind") in ("nut", "washer"):
                outer, inner, height = (occ.get(k) for k in (
                    "outer_diameter_mm", "inner_diameter_mm", "thickness_mm"))
                if not all(_is_num(x) and x > 0 for x in (outer, inner, height)) or outer <= inner:
                    raise ValueError(f"締結部品の外径・内径・厚さが不正: {name}")
                shape = Pos(0, 0, height / 2) * (
                    Cylinder(outer / 2, height) - Cylinder(inner / 2, height))
                faces = measure(shape)["cylindrical_faces"]
                occupied_sizes[name] = {
                    "outer_diameter_mm": next(2 * f["radius_mm"] for f in faces if f["outer"]),
                    "inner_diameter_mm": next(2 * f["radius_mm"] for f in faces if not f["outer"]),
                    "thickness_mm": basic_measure(shape)["bbox_size_mm"][2],
                }
            elif occ.get("kind") == "bolt":
                for key in ("shank_diameter_mm", "shank_length_mm",
                            "head_diameter_mm", "head_height_mm"):
                    if not _is_num(occ.get(key)) or occ[key] <= 0:
                        raise ValueError(f"fastener.occupied.{key} は正の数値が必要: {name}")
                if occ["head_diameter_mm"] < occ["shank_diameter_mm"]:
                    raise ValueError(f"fastener の頭部径が軸径未満: {name}")
                head = Pos(0, 0, occ["head_height_mm"] / 2) * Cylinder(
                    radius=occ["head_diameter_mm"] / 2, height=occ["head_height_mm"])
                shank = Pos(0, 0, -occ["shank_length_mm"] / 2) * Cylinder(
                    radius=occ["shank_diameter_mm"] / 2, height=occ["shank_length_mm"])
                if name in gap_targets:
                    cylinders[name], = measure(shank)["cylindrical_faces"]
                shape = head + shank
            else:
                raise ValueError(f"未知の fastener.occupied.kind: {name}")
            local_shape = shape
            shape, matrix, translation = apply_placement(shape, inst.get("placement"))
            if fastener_ap242:
                # 規格品は生成しない。宣言した占有形状だけを配置つきで書き出す。
                ref = inst.get("reference")
                if not isinstance(ref, dict):
                    raise ValueError(f"fastener.reference が必要: {name}")
                local_f_compound = Compound([local_shape])
                child, _, _ = apply_placement(local_f_compound, inst.get("placement"))
                child.label = FASTENER_LABEL_PREFIX + json.dumps(
                    [name, ref], ensure_ascii=False).encode().hex()
                fastener_children.append(child)
                if fastener_pmi:
                    occupied_pmi[name] = occ
                if part_pmi_ap242 or fastener_pmi:
                    fastener_entries.append((
                        name, child.label, Compound([local_shape]),
                        child.wrapped.Location()))
            shapes[name] = shape
            transforms[name] = (matrix, translation)
            kinds[name] = kind
            continue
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
        if "ap242" in req:
            # 元の Location ごと形状を内包し、製品の Location は宣言配置だけにする。
            # children を持たない葉にして、無名の子への製品名継承・連番化も防ぐ。
            shape = Compound([shape])
        shape, matrix, translation = apply_placement(shape, inst.get("placement"))
        if "ap242" in req:
            # STEP製品名の文字置換を避ける。外部STEPの参照は対象外。
            payload = json.dumps([name, inst.get("spec")], ensure_ascii=False)
            shape.label = "sumitsubo_" + payload.encode().hex()
        else:
            shape.label = name
        if part_pmi_ap242 or fastener_pmi:
            if kind == "part":
                part_entries.append((
                    name, shape.label, local_part_shape,
                    shape.wrapped.Location(), part_params[name] if part_pmi_ap242 else None))
            elif kind == "external_step":
                external_entries.append((
                    name, shape.label, local_external_compound,
                    shape.wrapped.Location()))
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
        quiet(constraint_measure, c, shapes, transforms, cylinders)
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
                 **basic_measure(shapes[name]),
                 **({"occupied_sizes": occupied_sizes[name]} if name in occupied_sizes else {}))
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
            if part_pmi_ap242 or fastener_pmi:
                summary = quiet(
                    export_assembly_ap242_with_pmi,
                    req.get("name") or "assembly",
                    part_entries, external_entries, fastener_entries, path, occupied_pmi)
                if part_pmi_ap242:
                    result["part_pmi_write"] = summary
            elif "ap242" in req:
                export_compound = compound
                if fastener_children:
                    # 子の付け替え（親の奪取）を避け、複製を束ねる。
                    export_compound = Compound(
                        label=req.get("name") or "assembly",
                        children=[copy.copy(c) for c in children] + fastener_children)
                quiet(export_assembly_ap242, export_compound, path)
            else:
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
            back_fasteners = []
            if "ap242" in req:
                back_fasteners = [c for c in back.children
                                  if c.label.startswith(FASTENER_LABEL_PREFIX)]
            base_back = back
            if back_fasteners:
                base_back = Compound(label=back.label, children=[
                    c for c in back.children if not c.label.startswith(FASTENER_LABEL_PREFIX)])
            measured = basic_measure(base_back)
            if measured["solid_count"] == 0:
                result["readback_error"] = "STEP読み戻しで形状が得られなかった（空形状）"
            else:
                if "ap242" in req:
                    measured["file_schema"] = _step_text_pmi(step_path)["file_schema"]
                    measured["components"] = read_assembly_components(base_back)
                    if fastener_ap242:
                        measured["fastener_components"] = read_fastener_components(back_fasteners)
                    if fastener_pmi:
                        kinds_by_name = {k: v["kind"] for k, v in occupied_pmi.items()}
                        pmi = quiet(read_assembly_part_pmi, step_path,
                                    part_params if part_pmi_ap242 else None, kinds_by_name)
                        measured["fastener_pmi"] = {
                            "read_ok": pmi["read_ok"],
                            "unassigned": pmi["unassigned"]["dimensions"],
                            "instances": pmi.pop("fasteners", {}),
                        }
                        if part_pmi_ap242:
                            measured["part_pmi"] = pmi
                    elif part_pmi_ap242:
                        measured["part_pmi"] = quiet(
                            read_assembly_part_pmi, step_path, part_params)
                    measured["children"] = sorted(c["instance"] for c in measured["components"])
                else:
                    measured["children"] = sorted(c.label for c in back.children)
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
    mea.add_argument("--steps", help="シャフト段のJSON（id/diameter_mm/z範囲、段5f）")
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
        steps = json.loads(args.steps) if args.steps else None
        return cmd_measure(args.step, keepout_box, args.part_type, hole_groups,
                           steps)
    except Exception as e:
        log(f"error: {type(e).__name__}: {e}")
        return fail(f"{type(e).__name__}: {e}")


if __name__ == "__main__":
    sys.exit(main())
