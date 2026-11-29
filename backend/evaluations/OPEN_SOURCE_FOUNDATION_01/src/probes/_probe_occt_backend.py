import json, math
from poc_ir import Sketch, Point, Line, Circle, Arc, Ellipse, Bezier, BSpline
from occt_backend import to_ocp, curve_from_ocp, edge_length, shape_bbox, wire_report, composite_wire, closed_composite_area, common_between, min_distance, offset_wire, transform_edge

# line
s=Sketch('line'); s.add_point(Point('a',0,0)); s.add_point(Point('b',10,0)); s.add_line(Line('l','a','b'))
e=to_ocp(s)['l']; print('line', e.record, edge_length(e.edge), shape_bbox(e.edge), curve_from_ocp(e))

# circle
s=Sketch('circle'); s.add_point(Point('c',0,0)); s.add_circle(Circle('c0','c',5))
e=to_ocp(s)['c0']; print('circle', edge_length(e.edge), curve_from_ocp(e))

# arc ccw and cw
for d,a0,a1 in [('ccw',0,90),('cw',90,0)]:
 s=Sketch('arc'); s.add_point(Point('c',0,0)); s.add_arc(Arc('a','c',5,a0,a1,direction=d))
 e=to_ocp(s)['a']; print('arc',d,e.record,edge_length(e.edge),curve_from_ocp(e))

# ellipse, bezier, bspline
s=Sketch('ellipse'); s.add_point(Point('c',0,0)); s.add_ellipse(Ellipse('e','c',6,3))
e=to_ocp(s)['e']; print('ellipse',edge_length(e.edge),curve_from_ocp(e))

s=Sketch('bezier'); s.add_bezier(Bezier('b',[(0,0),(3,4),(7,-4),(10,0)]))
e=to_ocp(s)['b']; print('bezier',edge_length(e.edge),curve_from_ocp(e))

s=Sketch('bs'); s.add_bspline(BSpline('s',[(0,0),(3,4),(7,-4),(10,0)],[0,1],[4,4],3))
e=to_ocp(s)['s']; print('bspline',edge_length(e.edge),curve_from_ocp(e))

# composite closed: rounded rectangle? simple square lines
s=Sketch('square')
for i,(x,y) in enumerate([(0,0),(10,0),(10,6),(0,6)]): s.add_point(Point(f'p{i}',x,y))
for i in range(4): s.add_line(Line(f'l{i}',f'p{i}',f'p{(i+1)%4}'))
c=composite_wire(s,['l0','l1','l2','l3']); print('wire',c['report']); print('area',closed_composite_area(s,['l0','l1','l2','l3']))
# intersections line-circle
s=Sketch('int'); s.add_point(Point('a',-10,0)); s.add_point(Point('b',10,0)); s.add_line(Line('l','a','b')); s.add_point(Point('c',0,0)); s.add_circle(Circle('c0','c',5))
ents=to_ocp(s); print('common', common_between(ents['l'].edge,ents['c0'].edge)); print('dist',min_distance(ents['l'].edge,ents['c0'].edge))
print('offset', offset_wire(c['wire'],1.0)); print('transform', transform_edge(ents['l'].edge,2,3))
