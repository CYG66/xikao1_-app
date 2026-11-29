import math
import time
t0=time.time()
from OCP.gp import gp_Pnt, gp_Dir, gp_Ax2, gp_Vec, gp_Trsf
from OCP.Geom import Geom_Line, Geom_Circle, Geom_TrimmedCurve, Geom_BezierCurve, Geom_BSplineCurve, Geom_Ellipse
from OCP.TColgp import TColgp_Array1OfPnt
from OCP.TColStd import TColStd_Array1OfReal, TColStd_Array1OfInteger
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire, BRepBuilderAPI_MakeFace, BRepBuilderAPI_Transform
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepTools import BRepTools
from OCP.BRep import BRep_Tool
print("import", time.time()-t0)

line = Geom_Line(gp_Pnt(0,0,0), gp_Dir(1,0,0))
print("line", line, line.FirstParameter(), line.LastParameter())
tr = Geom_TrimmedCurve(line, 0.0, 10.0)
e = BRepBuilderAPI_MakeEdge(tr).Edge()
print("edge", e, "done", BRepBuilderAPI_MakeEdge(tr).IsDone())
props=GProp_GProps(); BRepGProp.LinearProperties_s(e, props, False)
print("length", props.Mass())
box=Bnd_Box(); BRepBndLib.Add_s(e, box, False); print("bbox", box.Get())

circle=Geom_Circle(gp_Ax2(gp_Pnt(0,0,0), gp_Dir(0,0,1)), 5.0)
print("circle", circle, circle.FirstParameter(), circle.LastParameter())
arc=Geom_TrimmedCurve(circle, 0.0, math.pi/2, True)
ae=BRepBuilderAPI_MakeEdge(arc).Edge()
props=GProp_GProps(); BRepGProp.LinearProperties_s(ae, props, False); print("arc len", props.Mass())
wire=BRepBuilderAPI_MakeWire(ae).Wire(); print("wire", wire, "closed", BRep_Tool.IsClosed_s(wire), "valid", BRepCheck_Analyzer(wire).IsValid())

# bezier
poles=TColgp_Array1OfPnt(1,4)
for i,(x,y) in enumerate([(0,0),(3,4),(7,-4),(10,0)],1): poles.SetValue(i,gp_Pnt(x,y,0))
bez=Geom_BezierCurve(poles)
be=BRepBuilderAPI_MakeEdge(bez).Edge()
props=GProp_GProps(); BRepGProp.LinearProperties_s(be, props, False); print("bez len", props.Mass())

# bspline clamped cubic
poles=TColgp_Array1OfPnt(1,4)
for i,(x,y) in enumerate([(0,0),(3,4),(7,-4),(10,0)],1): poles.SetValue(i,gp_Pnt(x,y,0))
knots=TColStd_Array1OfReal(1,2); knots.SetValue(1,0.0); knots.SetValue(2,1.0)
mults=TColStd_Array1OfInteger(1,2); mults.SetValue(1,4); mults.SetValue(2,4)
bs=Geom_BSplineCurve(poles,knots,mults,3,False)
print("bs", bs.NbPoles(), bs.NbKnots(), bs.Degree(), bs.FirstParameter(), bs.LastParameter())
bse=BRepBuilderAPI_MakeEdge(bs).Edge()
props=GProp_GProps(); BRepGProp.LinearProperties_s(bse, props, False); print("bs len", props.Mass())

# face from closed circle
ce=BRepBuilderAPI_MakeEdge(Geom_TrimmedCurve(circle,0,2*math.pi,True)).Edge()
cw=BRepBuilderAPI_MakeWire(ce).Wire(); print("circle wire closed", BRep_Tool.IsClosed_s(cw))
face=BRepBuilderAPI_MakeFace(cw).Face(); props=GProp_GProps(); BRepGProp.SurfaceProperties_s(face,props); print("area",props.Mass(), "face valid", BRepCheck_Analyzer(face).IsValid())

# ellipse
ell=Geom_Ellipse(gp_Ax2(gp_Pnt(0,0,0),gp_Dir(0,0,1)), 6.0, 3.0)
ee=BRepBuilderAPI_MakeEdge(Geom_TrimmedCurve(ell,0,2*math.pi,True)).Edge()
props=GProp_GProps(); BRepGProp.LinearProperties_s(ee,props,False); print("ellipse perim",props.Mass())
# wire of line + arc? 
print("done", time.time()-t0)
