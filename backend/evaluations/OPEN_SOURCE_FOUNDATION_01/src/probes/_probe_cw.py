import math
from OCP.gp import gp_Pnt, gp_Dir, gp_Ax2
from OCP.Geom import Geom_Circle, Geom_TrimmedCurve
from OCP.GeomLProp import GeomLProp_CLProps
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge

def eval_curve(c, u):
    p=GeomLProp_CLProps(c,u,0,1e-9); return p.Value().X(), p.Value().Y()

for name, u1,u2,sense in [('ccw',0,math.pi/2,True),('cw_swap',0,math.pi/2,False),('cw_direct',math.pi/2,0,True)]:
    try:
        c=Geom_Circle(gp_Ax2(gp_Pnt(0,0,0),gp_Dir(0,0,1)),5)
        t=Geom_TrimmedCurve(c,u1,u2,sense)
        print(name,'params',t.FirstParameter(),t.LastParameter(),'start',eval_curve(t,t.FirstParameter()),'end',eval_curve(t,t.LastParameter()))
        e=BRepBuilderAPI_MakeEdge(t); print(' edge done',e.IsDone())
    except Exception as exc:
        print(name,'ERR',type(exc).__name__,exc)
