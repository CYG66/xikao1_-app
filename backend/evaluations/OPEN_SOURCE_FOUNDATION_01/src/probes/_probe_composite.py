import json, math
from poc_ir import Sketch, Point, Line, Arc, Circle, Bezier
from occt_backend import composite_wire, closed_composite_area, annulus_area, composite_continuity, route_a_report, route_b_report, to_ocp, section_between, min_distance, offset_wire, make_face, face_area

# stadium
s=Sketch('stadium')
s.add_point(Point('p0',0,0)); s.add_point(Point('p1',10,0)); s.add_point(Point('p2',10,4)); s.add_point(Point('p3',0,4))
s.add_point(Point('cR',10,2)); s.add_point(Point('cL',0,2))
s.add_line(Line('bottom','p0','p1')); s.add_arc(Arc('right','cR',2,-90,90,'ccw')); s.add_line(Line('top','p2','p3')); s.add_arc(Arc('left','cL',2,90,270,'ccw'))
refs=['bottom','right','top','left']
print('stadium wire',json.dumps(composite_wire(s,refs)['report'],indent=2))
print('stadium area',closed_composite_area(s,refs), 'expected',40+math.pi*4)
print('stadium continuity',json.dumps(composite_continuity(s,refs),indent=2))
print('routeA',json.dumps(route_a_report(s,refs),indent=2)); print('routeB',json.dumps(route_b_report(s,refs),indent=2))

# annulus
s=Sketch('annulus'); s.add_point(Point('c',0,0)); s.add_circle(Circle('outer','c',10)); s.add_circle(Circle('inner','c',4))
print('annulus',annulus_area(s,['outer'],['inner']), 'expected',math.pi*(100-16))

# line+bezier closed
s=Sketch('line_bezier'); s.add_point(Point('a',0,0)); s.add_point(Point('b',10,0)); s.add_line(Line('l','a','b')); s.add_bezier(Bezier('bez',[(10,0),(10,6),(0,6),(0,0)]))
refs=['l','bez']; print('linebez wire',composite_wire(s,refs)['report']); print('linebez area',closed_composite_area(s,refs)); print('linebez cont',composite_continuity(s,refs))

# tangent line + arc
s=Sketch('tangent_join'); s.add_point(Point('a',-5,0)); s.add_point(Point('b',0,0)); s.add_line(Line('l','a','b')); s.add_point(Point('c',0,2)); s.add_arc(Arc('arc','c',2,270,360,'ccw'))
print('tangent cont',json.dumps(composite_continuity(s,['l','arc']),indent=2))

# intersections line-circle
s=Sketch('int'); s.add_point(Point('a',-10,0)); s.add_point(Point('b',10,0)); s.add_line(Line('l','a','b')); s.add_point(Point('c',0,0)); s.add_circle(Circle('c0','c',5))
e=to_ocp(s); print('section',section_between(e['l'].edge,e['c0'].edge)); print('distance',min_distance(e['l'].edge,e['c0'].edge))
