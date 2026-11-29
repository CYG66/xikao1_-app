import json
from poc_ir import Sketch, Point, Line, Constraint
from planegcs_backend import solve_sketch

def base(name):
    s=Sketch(name)
    s.add_point(Point('a',0,0,fixed=True)); s.add_point(Point('b',10,0,fixed=True)); s.add_point(Point('c',0,0)); s.add_point(Point('d',10,0))
    s.add_line(Line('A','a','b',fixed=True)); s.add_line(Line('B','c','d'))
    return s
for kind in ('conflict','redundant'):
    s=base(kind)
    s.add_constraint(Constraint('p1','parallel',['B','A'],None,'B 平行 A'))
    if kind=='conflict':
        s.add_constraint(Constraint('p2','perpendicular',['B','A'],None,'B 垂直 A'))
    else:
        s.add_constraint(Constraint('p2','parallel',['B','A'],None,'B 平行 A（重复）'))
    r=solve_sketch(s)
    print(kind, json.dumps({k:v for k,v in r.to_dict().items() if k not in ('geometry','residuals')},ensure_ascii=False,indent=2))
    print(json.dumps(r.residuals,ensure_ascii=False,indent=2))
