from planegcs import Sketch
import math

for (a0, a1) in [(0.0, 90.0), (90.0, 0.0), (0.0, -90.0)]:
    s = Sketch()
    c = s.add_fixed_point(0.0, 0.0)
    r = s.add_fixed_param(5.0)
    sa = s.add_fixed_param(a0)
    ea = s.add_fixed_param(a1)
    ps = s.add_point(5 * math.cos(math.radians(a0)), 5 * math.sin(math.radians(a0)))
    pe = s.add_point(5 * math.cos(math.radians(a1)), 5 * math.sin(math.radians(a1)))
    arc = s.add_arc(c, ps, pe, r, sa, ea)
    print("input", a0, a1, "dof", s.dof(), "arc", s.get_arc(arc))
    st = s.solve()
    print(" status", st.name, "arc", s.get_arc(arc), "diag", s.diagnose())
