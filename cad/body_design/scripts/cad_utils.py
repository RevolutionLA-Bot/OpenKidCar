"""FreeCAD 无界面建模公共函数（freecadcmd 运行）。"""

import os

import FreeCAD as App
import Import
import MeshPart
import Part


def add_solid(doc, name, shape, color=None):
    obj = doc.addObject("Part::Feature", name)
    obj.Shape = shape
    if color and getattr(obj, "ViewObject", None) is not None:
        try:
            obj.ViewObject.ShapeColor = color
        except Exception:
            pass
    return obj


def export_model(doc, outdir, name, shapes, make_stl=True, stl_deflection=0.15):
    os.makedirs(outdir, exist_ok=True)
    doc.recompute()
    fcstd = os.path.join(outdir, name + ".FCStd")
    step = os.path.join(outdir, name + ".step")
    doc.saveAs(fcstd)
    Import.export(list(doc.Objects), step)
    if make_stl:
        compound = Part.makeCompound(shapes)
        mesh = MeshPart.meshFromShape(
            Shape=compound, LinearDeflection=stl_deflection,
            AngularDeflection=0.35, Relative=False)
        mesh.write(os.path.join(outdir, name + ".stl"))
    print("EXPORTED", name, fcstd, step)
