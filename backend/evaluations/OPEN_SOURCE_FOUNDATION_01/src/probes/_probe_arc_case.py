import json
from poc_ir import Sketch, Point, Arc, Constraint
from planegcs_backend import solve_sketch

for direction, a0, a1 in [('ccw',0.0,90.0),('cw',90.0,0.0)]:
    s=Sketch(f'arc_{direction}')
    s.add_point(Point('c',2,3,fixed=True))
    s.add_arc(Arc('a','c',5.0,a0,a1,direction=direction,fixed=True))
    s.add_constraint(Constraint('r','radius',['a'],5.0,'圆弧半径 5 mm'))
    r=solve_sketch(s)
    print(direction, r.status, r.all_constraints_satisfied, r.error, r.geometry['arcs'], r.geometry['points'])
    print(json.dumps(r.residuals,ensure_ascii=False))
