"""段5調査: OCCT XDE の GD&T（semantic PMI）を STEP AP242 で書き出し、読み戻せるかの最小実測。

板（80x40x3）に φ4.5 の穴を1つ開け、次の3種を付ける。
  - 寸法: 穴径 φ4.5、上の許容差・下の許容差は引数で与える
    （XCAFDimTolObjects_DimensionObject, Size_Diameter）。
    引数: 出力パス [上の許容差 [下の許容差]]。既定は 0.1 0.1。
    下の許容差は XCAF の流儀どおり大きさ（正の値）で渡すと、ファイルには
    負の lower_bound として書かれる。負の値を渡した場合の挙動も実測対象。
  - 幾何公差: 穴の円筒面に直角度 0.05、データム A（底面）参照
  - データム: 底面に A
書き出し後、GDT モードの STEPCAFControl_Reader で読み戻し、型・値・公差・
データム参照・付いている面の幾何（平面/円筒、半径）を JSON で出す。
"""

# OCCT の転送統計が標準出力に混ざらないようにする（標準出力は JSON のみ）
from OCP.Message import Message, Message_Gravity  # noqa: E402
for _printer in Message.DefaultMessenger_s().Printers():
    _printer.SetTraceLevel(Message_Gravity.Message_Fail)
import json
import sys
from pathlib import Path

from build123d import Box, Cylinder, Mode, BuildPart, Align, Axis
from OCP.TDocStd import TDocStd_Document
from OCP.TCollection import TCollection_ExtendedString, TCollection_HAsciiString
from OCP.XCAFDoc import (
    XCAFDoc_DocumentTool, XCAFDoc_Dimension, XCAFDoc_GeomTolerance, XCAFDoc_Datum,
)
from OCP.XCAFDimTolObjects import (
    XCAFDimTolObjects_DimensionObject, XCAFDimTolObjects_GeomToleranceObject,
    XCAFDimTolObjects_DatumObject,
    XCAFDimTolObjects_DimensionType_Size_Diameter,
    XCAFDimTolObjects_GeomToleranceType_Perpendicularity,
    XCAFDimTolObjects_GeomToleranceTypeValue_None,
)
from OCP.TDF import TDF_Label
from OCP.OCP.collections import Sequence_TDF_Label as TDF_LabelSequence
from OCP.STEPCAFControl import STEPCAFControl_Writer, STEPCAFControl_Reader, STEPCAFControl_Controller
from OCP.STEPControl import STEPControl_StepModelType
from OCP.Interface import Interface_Static
from OCP.IFSelect import IFSelect_ReturnStatus
from OCP.XSControl import XSControl_WorkSession
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAbs import GeomAbs_Plane, GeomAbs_Cylinder
from OCP.TopoDS import TopoDS
from OCP.XCAFApp import XCAFApp_Application


def make_part():
    with BuildPart() as p:
        Box(80, 40, 3, align=(Align.MIN, Align.MIN, Align.MIN))
        with BuildPart(mode=Mode.SUBTRACT):
            from build123d import Locations
            with Locations((20, 20, 0)):
                Cylinder(2.25, 3, align=(Align.CENTER, Align.CENTER, Align.MIN))
    return p.part


def surf_info(face):
    s = BRepAdaptor_Surface(TopoDS.Face(face))
    t = s.GetType()
    if t == GeomAbs_Cylinder:
        return {"kind": "cylinder", "radius": s.Cylinder().Radius()}
    if t == GeomAbs_Plane:
        n = s.Plane().Axis().Direction()
        loc = s.Plane().Location()
        return {"kind": "plane", "normal": [round(n.X(), 9), round(n.Y(), 9), round(n.Z(), 9)],
                "z": round(loc.Z(), 9)}
    return {"kind": str(t)}


def write(path, upper=0.1, lower=0.1):
    part = make_part()
    cyl = [f for f in part.faces() if surf_info(f.wrapped)["kind"] == "cylinder"][0]
    bottom = [f for f in part.faces()
              if surf_info(f.wrapped).get("kind") == "plane"
              and abs(abs(surf_info(f.wrapped)["normal"][2]) - 1) < 1e-9
              and abs(surf_info(f.wrapped)["z"]) < 1e-9][0]

    app = XCAFApp_Application.GetApplication_s()
    doc = TDocStd_Document(TCollection_ExtendedString("XmlXCAF"))
    app.InitDocument(doc)
    st = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    dt = XCAFDoc_DocumentTool.DimTolTool_s(doc.Main())
    root = st.AddShape(part.wrapped, False)
    cyl_l = st.AddSubShape(root, cyl.wrapped)
    bot_l = st.AddSubShape(root, bottom.wrapped)

    # 寸法（穴径）
    dim_l = dt.AddDimension()
    dim = XCAFDimTolObjects_DimensionObject()
    dim.SetType(XCAFDimTolObjects_DimensionType_Size_Diameter)
    dim.SetValue(4.5)
    dim.SetUpperTolValue(upper)
    dim.SetLowerTolValue(lower)
    XCAFDoc_Dimension.Set_s(dim_l).SetObject(dim)
    dt.SetDimension(cyl_l, dim_l)

    # データム A
    dat_l = dt.AddDatum()
    dat = XCAFDimTolObjects_DatumObject()
    dat.SetName(TCollection_HAsciiString("A"))
    dat.SetPosition(1)
    XCAFDoc_Datum.Set_s(dat_l).SetObject(dat)
    seq_b = TDF_LabelSequence(); seq_b.Append(bot_l)
    dt.SetDatum(seq_b, dat_l)

    # 直角度 0.05 | A
    gt_l = dt.AddGeomTolerance()
    gt = XCAFDimTolObjects_GeomToleranceObject()
    gt.SetType(XCAFDimTolObjects_GeomToleranceType_Perpendicularity)
    gt.SetValue(0.05)
    gt.SetTypeOfValue(XCAFDimTolObjects_GeomToleranceTypeValue_None)
    XCAFDoc_GeomTolerance.Set_s(gt_l).SetObject(gt)
    dt.SetGeomTolerance(cyl_l, gt_l)
    dt.SetDatumToGeomTol(dat_l, gt_l)

    STEPCAFControl_Controller.Init_s()
    ok_schema = Interface_Static.SetCVal_s("write.step.schema", "AP242DIS")
    w = STEPCAFControl_Writer(XSControl_WorkSession(), False)
    w.SetDimTolMode(True)
    w.SetNameMode(True)
    w.Transfer(doc, STEPControl_StepModelType.STEPControl_AsIs)
    st_ = w.Write(str(path))
    return {"schema_set": bool(ok_schema),
            "schema_now": Interface_Static.CVal_s("write.step.schema"),
            "write_ok": st_ == IFSelect_ReturnStatus.IFSelect_RetDone}


def shapes_of(dt, lab):
    first, second = TDF_LabelSequence(), TDF_LabelSequence()
    dt.GetRefShapeLabel_s(lab, first, second)
    st = dt.ShapeTool()
    out = []
    for i in range(1, first.Length() + 1):
        out.append(surf_info(st.GetShape_s(first.Value(i))))
    return out


def read(path):
    app = XCAFApp_Application.GetApplication_s()
    doc = TDocStd_Document(TCollection_ExtendedString("XmlXCAF"))
    app.InitDocument(doc)
    r = STEPCAFControl_Reader()
    r.SetGDTMode(True)
    r.SetNameMode(True)
    status = r.ReadFile(str(path))
    ok = r.Transfer(doc)
    dt = XCAFDoc_DocumentTool.DimTolTool_s(doc.Main())
    res = {"read_ok": status == IFSelect_ReturnStatus.IFSelect_RetDone and ok,
           "dimensions": [], "geom_tolerances": [], "datums": []}
    seq = TDF_LabelSequence(); dt.GetDimensionLabels(seq)
    for i in range(1, seq.Length() + 1):
        lab = seq.Value(i)
        assert lab.IsAttribute(XCAFDoc_Dimension.GetID_s())
        # Set_s は既存の属性があればそれを返す（OCCT XCAFDoc_Dimension::Set）。
        # OCP では FindAttribute の出力引数が Python 側へ戻らないためこの形で取る。
        o = XCAFDoc_Dimension.Set_s(lab).GetObject()
        res["dimensions"].append({"type": str(o.GetType()), "value": o.GetValue(),
            "upper_tol": o.GetUpperTolValue(), "lower_tol": o.GetLowerTolValue(),
            "shapes": shapes_of(dt, lab)})
    seq = TDF_LabelSequence(); dt.GetGeomToleranceLabels(seq)
    for i in range(1, seq.Length() + 1):
        lab = seq.Value(i)
        assert lab.IsAttribute(XCAFDoc_GeomTolerance.GetID_s())
        o = XCAFDoc_GeomTolerance.Set_s(lab).GetObject()
        ds = TDF_LabelSequence(); dt.GetDatumOfTolerLabels_s(lab, ds)
        names = []
        for j in range(1, ds.Length() + 1):
            assert ds.Value(j).IsAttribute(XCAFDoc_Datum.GetID_s())
            names.append(XCAFDoc_Datum.Set_s(ds.Value(j)).GetObject().GetName().ToCString())
        res["geom_tolerances"].append({"type": str(o.GetType()), "value": o.GetValue(),
            "datums": names, "shapes": shapes_of(dt, lab)})
    seq = TDF_LabelSequence(); dt.GetDatumLabels(seq)
    for i in range(1, seq.Length() + 1):
        lab = seq.Value(i)
        assert lab.IsAttribute(XCAFDoc_Datum.GetID_s())
        res["datums"].append({"name": XCAFDoc_Datum.Set_s(lab).GetObject().GetName().ToCString(),
                              "shapes": shapes_of(dt, lab)})
    return res


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.parent.mkdir(parents=True, exist_ok=True)
    upper = float(sys.argv[2]) if len(sys.argv) > 2 else 0.1
    lower = float(sys.argv[3]) if len(sys.argv) > 3 else 0.1
    wres = write(out, upper, lower)
    wres["declared_upper_tol"] = upper
    wres["declared_lower_tol"] = lower
    text = out.read_text(errors="replace")
    ents = {}
    for key in ["FILE_SCHEMA", "AP242", "AUTOMOTIVE_DESIGN", "DIMENSIONAL_SIZE",
                "PLUS_MINUS_TOLERANCE", "TOLERANCE_VALUE", "PERPENDICULARITY_TOLERANCE",
                "DATUM_FEATURE", "DATUM_SYSTEM", "DATUM_REFERENCE", "GEOMETRIC_TOLERANCE_WITH_DATUM_REFERENCE"]:
        ents[key] = text.count(key)
    lines = text.splitlines()
    i = [k for k, l in enumerate(lines) if "FILE_SCHEMA" in l][0]
    schema_line = " ".join(x.strip() for x in lines[i:i + 3])
    tol_lines = [l for l in lines if "MEASURE_WITH_UNIT(" in l and "LENGTH" not in l]
    print(json.dumps({"write": wres, "schema_line": schema_line, "entity_counts": ents, "tolerance_measure_lines": tol_lines,
                      "readback": read(out)}, ensure_ascii=False, indent=1))
