from planegcs import Sketch, SolveStatus

s = Sketch()
p1 = s.add_fixed_point(0.0, 0.0)
p2 = s.add_point(9.8, 0.2)
p3 = s.add_point(10.1, 5.8)
p4 = s.add_point(0.2, 6.1)
l1 = s.add_line(p1, p2)
l2 = s.add_line(p2, p3)
l3 = s.add_line(p3, p4)
l4 = s.add_line(p4, p1)
s.horizontal(l1)
s.vertical(l2)
s.horizontal(l3)
s.vertical(l4)
s.set_p2p_distance(p1, p2, 10.0)
s.set_p2p_distance(p2, p3, 6.0)
print("dof before", s.dof())
status = s.solve()
print("status", status, status.name)
d = s.diagnose()
print("diagnosis", d, type(d))
print("attrs", [x for x in dir(d) if not x.startswith('_')])
for a in ["dof", "conflicting", "redundant"]:
    try:
        print(a, getattr(d, a))
    except Exception as e:
        print(a, "ERR", e)
for name, p in [("p1", p1), ("p2", p2), ("p3", p3), ("p4", p4)]:
    print(name, s.get_point(p))
for name, l in [("l1", l1), ("l2", l2)]:
    info = s.get_line(l)
    print(name, info, [x for x in dir(info) if not x.startswith('_')])
