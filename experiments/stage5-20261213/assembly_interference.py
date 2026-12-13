"""段5調査: アセンブリ配置と部品間干渉・最小すきまを build123d 0.14.0 でどこまで測れるか。

1. 配置: Location による直接配置と RigidJoint による拘束配置が同じ位置になるか。
2. 干渉: 部品対ごとに交差体積（BRepAlgoAPI_Common 由来）と最小距離
   （BRepExtrema_DistShapeShape 由来）を測り、干渉／接触／すきま不足／十分を区別できるか。
3. 自由形状の隣接部品: 穴に通したシャフトを、軸平行の箱（AABB）で近似した場合と
   実形状の場合ですきま判定が変わるか。
4. 往復: アセンブリを STEP に書き出して読み戻し、部品数・名前・配置と干渉結果が一致するか。
5. 計算量: N 部品の全対検査と、すきま分だけ膨らませた AABB で絞った検査の時間。
"""

# OCCT の転送統計が標準出力に混ざらないようにする（標準出力は JSON のみ）
from OCP.Message import Message, Message_Gravity  # noqa: E402
for _printer in Message.DefaultMessenger_s().Printers():
    _printer.SetTraceLevel(Message_Gravity.Message_Fail)
import itertools
import json
import sys
import time
from pathlib import Path

from build123d import (Box, Cylinder, Compound, Location, Align, RigidJoint, BuildPart,
                       Mode, Locations, export_step, import_step, Axis)


def bracket():
    with BuildPart() as p:
        Box(80, 40, 3, align=(Align.MIN, Align.MIN, Align.MIN))
        Box(80, 3, 30, align=(Align.MIN, Align.MIN, Align.MIN))
    return p.part


def pair_metrics(a, b, gap):
    t0 = time.perf_counter()
    common = a.intersect(b)
    vol = sum(s.volume for s in common.solids()) if common else 0.0
    dist = a.distance_to(b)
    if vol > 1e-6:
        verdict = "interfere"
    elif dist <= 1e-6:
        verdict = "touch"
    elif dist < gap:
        verdict = "gap_short"
    else:
        verdict = "clear"
    return {"common_volume_mm3": round(vol, 6), "min_distance_mm": round(dist, 6),
            "verdict": verdict, "seconds": round(time.perf_counter() - t0, 4)}


def placement():
    base = bracket(); base.label = "bracket"
    RigidJoint("top_mount", base, Location((40, 20, 3)))
    shaft = Cylinder(5, 50, align=(Align.CENTER, Align.CENTER, Align.MIN)); shaft.label = "shaft"
    RigidJoint("foot", shaft, Location((0, 0, 0)))
    base.joints["top_mount"].attach(shaft.joints["foot"])
    direct = Cylinder(5, 50, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(Location((40, 20, 3)))
    bb_j, bb_d = shaft.bounding_box(), direct.bounding_box()
    same = all(abs(getattr(bb_j.min, k) - getattr(bb_d.min, k)) < 1e-9 and
               abs(getattr(bb_j.max, k) - getattr(bb_d.max, k)) < 1e-9 for k in "XYZ")
    return {"joint_vs_direct_same_bbox": same,
            "joint_location": [round(v, 9) for v in tuple(shaft.location.position)]}


def cases(gap=1.0):
    br = bracket()
    out = {}
    out["interfere"] = pair_metrics(br, Box(10, 10, 10).moved(Location((40, 20, 0))), gap)
    out["touch"] = pair_metrics(br, Box(10, 10, 10, align=(Align.MIN,) * 3).moved(Location((10, 10, 3))), gap)
    out["gap_short"] = pair_metrics(br, Box(10, 10, 10, align=(Align.MIN,) * 3).moved(Location((10, 10, 3.5))), gap)
    out["clear"] = pair_metrics(br, Box(10, 10, 10, align=(Align.MIN,) * 3).moved(Location((10, 10, 5))), gap)
    # 自由形状: 穴 φ12 の板に φ10 のシャフトを通す（半径方向すきま 1.0mm）。
    # 要求すきま 0.8mm なら実形状は clear。シャフトを AABB（10x10 の角柱）で
    # 近似すると角が穴の縁を越え、干渉と誤判定されるかを見る。
    with BuildPart() as pp:
        Box(80, 40, 3, align=(Align.MIN, Align.MIN, Align.MIN))
        with BuildPart(mode=Mode.SUBTRACT):
            with Locations((40, 20, 0)):
                Cylinder(6, 3, align=(Align.CENTER, Align.CENTER, Align.MIN))
    plate = pp.part
    shaft = Cylinder(5, 30).moved(Location((40, 20, 1.5)))
    bb = shaft.bounding_box()
    out["freeform_shaft_in_hole_exact"] = pair_metrics(plate, shaft, 0.8)
    out["freeform_shaft_in_hole_as_aabb"] = pair_metrics(
        plate, Box(bb.size.X, bb.size.Y, bb.size.Z).moved(Location(bb.center())), 0.8)
    return out


def roundtrip(path, gap=1.0):
    br = bracket(); br.label = "bracket"
    pl = Box(10, 10, 10, align=(Align.MIN,) * 3).moved(Location((10, 10, 3.5))); pl.label = "block"
    sh = Cylinder(5, 60, rotation=(0, 90, 0)).moved(Location((40, 20, 9.2))); sh.label = "shaft"
    asm = Compound(label="asm", children=[br, pl, sh])
    export_step(asm, str(path))
    back = import_step(str(path))
    leaves = [c for c in back.descendants if not c.children] if hasattr(back, "descendants") else []
    names = sorted(c.label for c in leaves)
    def verdicts(parts):
        return {f"{a.label}|{b.label}": pair_metrics(a, b, gap)["verdict"]
                for a, b in itertools.combinations(sorted(parts, key=lambda c: c.label), 2)}
    # 読み戻しの葉を global_location で置いた場合と、葉の location のままの場合を比べる
    def glob(c):
        from build123d import Shape
        sh = Shape.cast(c.wrapped.Located(c.global_location.wrapped)); sh.label = c.label
        return sh
    before = verdicts([br, pl, sh])
    after_global = verdicts([glob(c) for c in leaves])
    after_local = verdicts(leaves)
    return {"leaf_names": names, "before": before, "after_global_location": after_global,
            "after_local_only": after_local, "match": before == after_global}


def scaling(n, gap=1.0, pitch=10.8):
    # n 個の 10mm 立方体を pitch 間隔の格子に置く（隣とのすきま 0.8mm < gap なので
    # 隣接対はすべてすきま不足、それ以外は十分離れている）。
    # 1対の検査は交差体積（ブール演算）と最小距離の両方とする。
    side = int(round(n ** (1 / 3) + 0.4999))
    parts = []
    for i, j, k in itertools.product(range(side), repeat=3):
        if len(parts) >= n:
            break
        parts.append(Box(10, 10, 10).moved(Location((i * pitch, j * pitch, k * pitch))))

    def bad(a, b):
        common = a.intersect(b)
        vol = sum(x.volume for x in common.solids()) if common else 0.0
        return vol > 1e-6 or a.distance_to(b) < gap

    t0 = time.perf_counter()
    full = sum(1 for a, b in itertools.combinations(parts, 2) if bad(a, b))
    t_full = time.perf_counter() - t0
    t0 = time.perf_counter()
    boxes = [(tuple(p.bounding_box().min), tuple(p.bounding_box().max)) for p in parts]

    def near(b1, b2):
        return all(b1[0][k] - gap <= b2[1][k] and b2[0][k] - gap <= b1[1][k] for k in range(3))

    cand = [(a, b) for a, b in itertools.combinations(range(len(parts)), 2) if near(boxes[a], boxes[b])]
    pruned = sum(1 for a, b in cand if bad(parts[a], parts[b]))
    t_pruned = time.perf_counter() - t0
    return {"n": n, "pairs": n * (n - 1) // 2, "aabb_candidates": len(cand),
            "full_seconds": round(t_full, 3), "pruned_seconds": round(t_pruned, 3),
            "violations_full": full, "violations_pruned": pruned}


if __name__ == "__main__":
    out = Path(sys.argv[1]); out.parent.mkdir(parents=True, exist_ok=True)
    res = {"placement": placement(), "cases": cases(), "roundtrip": roundtrip(out),
           "scaling": [scaling(n) for n in (8, 27, 64, 125)]}
    print(json.dumps(res, ensure_ascii=False, indent=1))
