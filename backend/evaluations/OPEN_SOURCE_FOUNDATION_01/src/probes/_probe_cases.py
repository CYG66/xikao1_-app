import json
from poc_ir import Sketch, Point, Line, Circle, Arc, Constraint
from planegcs_backend import solve_sketch

# tangent line-circle
s=Sketch('tangent_line_circle')
s.add_point(Point('a',-10,0,fixed=True)); s.add_point(Point('b',10,0,fixed=True))
s.add_line(Line('l','a','b',fixed=True))
s.add_point(Point('c',0,4)); s.add_circle(Circle('circle','c',2.0))
s.add_constraint(Constraint('radius','radius',['circle'],3.0,'半径 3 mm'))
s.add_constraint(Constraint('tangent','tangent_line_circle',['l','circle'],None,'圆与直线相切'))
r=solve_sketch(s)
print(json.dumps({k:v for k,v in r.to_dict().items() if k not in ('geometry','residuals')},ensure_ascii=False,indent=2))
print(json.dumps(r.residuals,ensure_ascii=False,indent=2))
print(r.geometry['points'], r.geometry['circles'])

# concentric + equal radius + distance
s=Sketch('three_circles')
s.add_point(Point('a',0,0,fixed=True)); s.add_point(Point('b',10,3)); s.add_point(Point('c',20,-4))
s.add_circle(Circle('ca','a',2.0,fixed=True)); s.add_circle(Circle('cb','b',4.0)); s.add_circle(Circle('cc','c',5.0))
s.add_constraint(Constraint('con','concentric',['cb','ca'],None,'B 与 A 同心'))
s.add_constraint(Constraint('dist','distance',['cc','cb'],8.0,'C 与 B 圆心距 8'))
s.add_constraint(Constraint('eq','equal_radius',['cb','ca'],None,'B 与 A 等半径'))
r=solve_sketch(s)
print('three', json.dumps({k:v for k,v in r.to_dict().items() if k not in ('geometry','residuals')},ensure_ascii=False,indent=2))
print(json.dumps(r.residuals,ensure_ascii=False,indent=2))
print(r.geometry['points'], r.geometry['circles'])
