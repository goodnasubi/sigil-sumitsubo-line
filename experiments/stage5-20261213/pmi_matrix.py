"""段5調査: AP242 書き出しで OCCT XDE の GD&T・材料・検証特性・注記が
どこまで書けて読み戻せるかの対応表を実測する。

部品は 80x40x3 の板に φ4.5 穴1つ。付けるもの:
  D1 線形距離寸法（x=0 面と x=80 面、80 +0/-0.5）
  D2 穴径寸法（φ4.5 ±0.1）
  D3 板厚寸法（3 ±0.1、Size_Thickness、上下面）
  G1 平面度 0.05（上面、データムなし）
  G2 平行度 0.1 | A（上面）
  G3 位置度 φ0.2 | A | B | C（穴）
  G4 直角度 0.05 | A（x=0 面）
  データム A（底面）, B（y=0 面）, C（x=0 面）
  材料 aluminum_5052 密度 2.68 g/cm3（XCAFDoc_MaterialTool）
  検証特性 体積・重心（XCAFDoc_Volume / XCAFDoc_Centroid, PropsMode）
  注記 コメント1件（XCAFDoc_NotesTool）
"""

# OCCT の転送統計が標準出力に混ざらないようにする（標準出力は JSON のみ）
from OCP.Message import Message, Message_Gravity  # noqa: E402
for _printer in Message.DefaultMessenger_s().Printers():
    _printer.SetTraceLevel(Message_Gravity.Message_Fail)
import json
import sys
from pathlib import Path

from build123d import Box, Cylinder, Mode, BuildPart, Align, Locations
from OCP.TDocStd import TDocStd_Document
from OCP.TCollection import (TCollection_ExtendedString, TCollection_HAsciiString)
from OCP.XCAFDoc import (XCAFDoc_DocumentTool, XCAFDoc_Dimension, XCAFDoc_GeomTolerance,
                         XCAFDoc_Datum, XCAFDoc_Material, XCAFDoc_Volume, XCAFDoc_Centroid)
import OCP.XCAFDimTolObjects as X
from OCP.OCP.collections import Sequence_TDF_Label as Seq
from OCP.STEPCAFControl import (STEPCAFControl_Writer, STEPCAFControl_Reader,
                                STEPCAFControl_Controller)
from OCP.STEPControl import STEPControl_StepModelType
from OCP.Interface import Interface_Static
from OCP.IFSelect import IFSelect_ReturnStatus
from OCP.XSControl import XSControl_WorkSession
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAbs import GeomAbs_Plane, GeomAbs_Cylinder
from OCP.TopoDS import TopoDS
from OCP.XCAFApp import XCAFApp_Application
from OCP.gp import gp_Pnt


def part():
    with BuildPart() as p:
        Box(80, 40, 3, align=(Align.MIN, Align.MIN, Align.MIN))
        with BuildPart(mode=Mode.SUBTRACT):
            with Locations((20, 20, 0)):
                Cylinder(2.25, 3, align=(Align.CENTER, Align.CENTER, Align.MIN))
    return p.part


def info(face):
    s = BRepAdaptor_Surface(TopoDS.Face(face))
    if s.GetType() == GeomAbs_Cylinder:
        c = s.Cylinder()
        return {"kind": "cylinder", "radius": round(c.Radius(), 9)}
    if s.GetType() == GeomAbs_Plane:
        pl = s.Plane(); n = pl.Axis().Direction(); o = pl.Location()
        ax = max(range(3), key=lambda k: abs([n.X(), n.Y(), n.Z()][k]))
        return {"kind": "plane", "axis": "xyz"[ax],
                "at": round([o.X(), o.Y(), o.Z()][ax], 9)}
    return {"kind": "other"}


def plane(p, axis, at):
    return [f for f in p.faces() if info(f.wrapped) == {"kind": "plane", "axis": axis, "at": at}][0]


def new_doc():
    doc = TDocStd_Document(TCollection_ExtendedString("XmlXCAF"))
    XCAFApp_Application.GetApplication_s().InitDocument(doc)
    return doc


def seq(*labels):
    s = Seq()
    for l in labels:
        s.Append(l)
    return s


def write(path):
    p = part()
    doc = new_doc()
    st = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    dt = XCAFDoc_DocumentTool.DimTolTool_s(doc.Main())
    root = st.AddShape(p.wrapped, False)
    sub = lambda f: st.AddSubShape(root, f.wrapped)
    cyl = sub([f for f in p.faces() if info(f.wrapped)["kind"] == "cylinder"][0])
    x0, x80 = sub(plane(p, "x", 0.0)), sub(plane(p, "x", 80.0))
    y0 = sub(plane(p, "y", 0.0))
    z0, z3 = sub(plane(p, "z", 0.0)), sub(plane(p, "z", 3.0))

    def dim(kind, value, up, lo, first, second=None):
        l = dt.AddDimension(); o = X.XCAFDimTolObjects_DimensionObject()
        o.SetType(kind); o.SetValue(value); o.SetUpperTolValue(up); o.SetLowerTolValue(lo)
        XCAFDoc_Dimension.Set_s(l).SetObject(o)
        if second is None:
            dt.SetDimension(first, l)
        else:
            dt.SetDimension(first, second, l)

    dim(X.XCAFDimTolObjects_DimensionType_Location_LinearDistance, 80.0, 0.0, 0.5, x0, x80)
    dim(X.XCAFDimTolObjects_DimensionType_Size_Diameter, 4.5, 0.1, 0.1, cyl)
    dim(X.XCAFDimTolObjects_DimensionType_Size_Thickness, 3.0, 0.1, 0.1, z0, z3)

    datums = {}
    for i, (name, lab) in enumerate([("A", z0), ("B", y0), ("C", x0)], start=1):
        l = dt.AddDatum(); o = X.XCAFDimTolObjects_DatumObject()
        o.SetName(TCollection_HAsciiString(name)); o.SetPosition(i)
        XCAFDoc_Datum.Set_s(l).SetObject(o); dt.SetDatum(seq(lab), l); datums[name] = l

    def gtol(kind, value, target, refs, diameter_zone=False):
        l = dt.AddGeomTolerance(); o = X.XCAFDimTolObjects_GeomToleranceObject()
        o.SetType(kind); o.SetValue(value)
        o.SetTypeOfValue(X.XCAFDimTolObjects_GeomToleranceTypeValue_Diameter if diameter_zone
                         else X.XCAFDimTolObjects_GeomToleranceTypeValue_None)
        XCAFDoc_GeomTolerance.Set_s(l).SetObject(o); dt.SetGeomTolerance(target, l)
        for r in refs:
            dt.SetDatumToGeomTol(datums[r], l)

    gtol(X.XCAFDimTolObjects_GeomToleranceType_Flatness, 0.05, z3, [])
    gtol(X.XCAFDimTolObjects_GeomToleranceType_Parallelism, 0.1, z3, ["A"])
    gtol(X.XCAFDimTolObjects_GeomToleranceType_Position, 0.2, cyl, ["A", "B", "C"], True)
    gtol(X.XCAFDimTolObjects_GeomToleranceType_Perpendicularity, 0.05, x0, ["A"])

    mt = XCAFDoc_DocumentTool.MaterialTool_s(doc.Main())
    mt.SetMaterial(root, TCollection_HAsciiString("aluminum_5052"),
                   TCollection_HAsciiString("sheet"), 2.68,
                   TCollection_HAsciiString("density"), TCollection_HAsciiString("POSITIVE_RATIO_MEASURE"))
    vol = p.volume
    XCAFDoc_Volume.Set_s(root, vol)
    c = p.center()
    XCAFDoc_Centroid.Set_s(root, gp_Pnt(c.X, c.Y, c.Z))

    nt = XCAFDoc_DocumentTool.NotesTool_s(doc.Main())
    note = nt.CreateComment(TCollection_ExtendedString("sumitsubo"),
                            TCollection_ExtendedString("2026-12-13T00:00:00"),
                            TCollection_ExtendedString("deburr all edges"))
    nt.AddNote(note.Label(), root)

    STEPCAFControl_Controller.Init_s()
    Interface_Static.SetCVal_s("write.step.schema", "AP242DIS")
    w = STEPCAFControl_Writer(XSControl_WorkSession(), False)
    for m in ("SetDimTolMode", "SetNameMode", "SetMaterialMode", "SetPropsMode"):
        getattr(w, m)(True)
    w.Transfer(doc, STEPControl_StepModelType.STEPControl_AsIs)
    ok = w.Write(str(path)) == IFSelect_ReturnStatus.IFSelect_RetDone
    return {"write_ok": ok, "volume_mm3": vol, "centroid": [c.X, c.Y, c.Z]}


def refs(dt, lab):
    a, b = Seq(), Seq()
    dt.GetRefShapeLabel_s(lab, a, b)
    st = dt.ShapeTool()
    return ([info(st.GetShape_s(a.Value(i))) for i in range(1, a.Length() + 1)],
            [info(st.GetShape_s(b.Value(i))) for i in range(1, b.Length() + 1)])


def read(path):
    doc = new_doc()
    r = STEPCAFControl_Reader()
    for m in ("SetGDTMode", "SetNameMode", "SetMatMode", "SetPropsMode"):
        getattr(r, m)(True)
    ok = r.ReadFile(str(path)) == IFSelect_ReturnStatus.IFSelect_RetDone and r.Transfer(doc)
    dt = XCAFDoc_DocumentTool.DimTolTool_s(doc.Main())
    out = {"read_ok": bool(ok), "dimensions": [], "geom_tolerances": [], "datums": []}
    s = Seq(); dt.GetDimensionLabels(s)
    for i in range(1, s.Length() + 1):
        l = s.Value(i); o = XCAFDoc_Dimension.Set_s(l).GetObject(); f, g = refs(dt, l)
        out["dimensions"].append({"type": o.GetType().name, "value": o.GetValue(),
                                  "upper": o.GetUpperTolValue(), "lower": o.GetLowerTolValue(),
                                  "first": f, "second": g})
    s = Seq(); dt.GetGeomToleranceLabels(s)
    for i in range(1, s.Length() + 1):
        l = s.Value(i); o = XCAFDoc_GeomTolerance.Set_s(l).GetObject(); f, _ = refs(dt, l)
        ds = Seq(); dt.GetDatumOfTolerLabels_s(l, ds)
        names = [XCAFDoc_Datum.Set_s(ds.Value(j)).GetObject().GetName().ToCString()
                 for j in range(1, ds.Length() + 1)]
        out["geom_tolerances"].append({"type": o.GetType().name, "value": o.GetValue(),
                                       "zone": o.GetTypeOfValue().name, "datums": names,
                                       "target": f})
    s = Seq(); dt.GetDatumLabels(s)
    for i in range(1, s.Length() + 1):
        l = s.Value(i); f, _ = refs(dt, l)
        out["datums"].append({"name": XCAFDoc_Datum.Set_s(l).GetObject().GetName().ToCString(),
                              "target": f})
    mt = XCAFDoc_DocumentTool.MaterialTool_s(doc.Main())
    ms = Seq(); mt.GetMaterialLabels(ms)
    mats = []
    for i in range(1, ms.Length() + 1):
        a = XCAFDoc_Material()
        if ms.Value(i).FindAttribute(XCAFDoc_Material.GetID_s(), a):
            mats.append({"name": a.GetName().ToCString(), "density": a.GetDensity(),
                         "dens_val_type": a.GetDensValType().ToCString()})
    out["materials"] = mats
    st = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    fr = Seq(); st.GetFreeShapes(fr)
    props = []
    for i in range(1, fr.Length() + 1):
        l = fr.Value(i)
        v = XCAFDoc_Volume(); c = XCAFDoc_Centroid()
        hv = l.FindAttribute(XCAFDoc_Volume.GetID_s(), v)
        hc = l.FindAttribute(XCAFDoc_Centroid.GetID_s(), c)
        props.append({"has_volume": bool(hv), "volume": v.Get() if hv else None,
                      "has_centroid": bool(hc),
                      "centroid": [c.Get().X(), c.Get().Y(), c.Get().Z()] if hc else None})
    out["validation_props"] = props
    nt = XCAFDoc_DocumentTool.NotesTool_s(doc.Main())
    out["notes_count"] = nt.NbNotes()
    return out


if __name__ == "__main__":
    path = Path(sys.argv[1]); path.parent.mkdir(parents=True, exist_ok=True)
    w = write(path)
    text = path.read_text(errors="replace")
    keys = ["MATERIAL_DESIGNATION", "MATERIAL_PROPERTY", "DENSITY", "aluminum_5052",
            "geometric validation property", "volume measure", "centre point",
            "deburr all edges", "FLATNESS_TOLERANCE", "PARALLELISM_TOLERANCE",
            "POSITION_TOLERANCE", "PERPENDICULARITY_TOLERANCE", "DIMENSIONAL_LOCATION",
            "DIMENSIONAL_SIZE", "DATUM_SYSTEM", "GEOMETRIC_TOLERANCE_WITH_MODIFIERS",
            "DRAUGHTING_MODEL", "TESSELLATED_ANNOTATION_OCCURRENCE", "ANNOTATION"]
    print(json.dumps({"write": w, "text_counts": {k: text.count(k) for k in keys},
                      "readback": read(path)}, ensure_ascii=False, indent=1))
