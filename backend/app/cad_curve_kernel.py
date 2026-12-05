"""Curve math adapter: ezdxf evaluation, SciPy basis conversion, CAD budgets.

No language interpretation, geometry generation or acceptance decisions here.
Positive rational Bernstein hulls bound each chord's geometric deviation.
"""
from functools import lru_cache
import math

from ezdxf.math import BSpline, Vec3, split_bezier


class CurvePrecisionError(ValueError):
    pass


@lru_cache(maxsize=128)
def spline_curve(controls, degree, knots=(), weights=()):
    return BSpline([(x,y,0) for x,y in controls], order=degree+1,
                   knots=knots or None, weights=weights or None)


def domain(curve):
    knots=curve.knots()
    return knots[curve.degree], knots[-curve.order]


@lru_cache(maxsize=128)
def bernstein_spans(curve):
    """Convert each valid knot span to homogeneous Bernstein controls.

    The library conversion also handles unclamped periodic knot vectors.
    Homogeneous coordinates preserve rational weights when subdividing.
    """
    import numpy as np
    from scipy.interpolate import PPoly, BPoly
    weights=np.asarray(curve.weights() or [1.0]*curve.count)
    if not np.isfinite(weights).all() or np.any(weights<=0):
        raise CurvePrecisionError('无法用正权重控制包络证明此样条的离散精度')
    controls=np.array([(p.x*w,p.y*w,w) for p,w in zip(curve.control_points,weights)])
    pieces=[BPoly.from_power_basis(PPoly.from_spline((curve.knots(),controls[:,axis],curve.degree)))
            for axis in range(3)]
    start,end=domain(curve);result=[]
    for i,(a,b) in enumerate(zip(pieces[0].x,pieces[0].x[1:])):
        if not start<=a<b<=end:continue
        points=tuple(Vec3(*(p.c[j,i] for p in pieces)) for j in range(curve.order))
        if any(not all(math.isfinite(v) for v in p) or p.z<=0 for p in points):
            raise CurvePrecisionError('样条控制包络包含无效数值')
        result.append((float(a),float(b),points))
    return tuple(result)


def _xy(p):
    return p.x/p.z,p.y/p.z


def _distance(p,a,b):
    dx,dy=b[0]-a[0],b[1]-a[1];length=dx*dx+dy*dy
    t=max(0.,min(1.,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/length)) if length else 0.
    return math.hypot(p[0]-a[0]-t*dx,p[1]-a[1]-t*dy)


def _hull_error(points,a,b):
    return max(_distance(_xy(p),a,b) for p in points)


def _split(points,t):
    # ezdxf returns the right controls from the old end towards the split.
    left,right=split_bezier(points,t)
    return left,list(reversed(right))


def _tight_chord_bound(points,a,b,levels=2):
    # Subdivide the hull, not the delivered chord: a coarse hull can exceed
    # tolerance even when that same chord is accurate. Every sub-hull still
    # bounds the exact curve, and adds no output points.
    if not levels:return _hull_error(points,a,b)
    left,right=_split(points,.5)
    return max(_tight_chord_bound(left,a,b,levels-1),_tight_chord_bound(right,a,b,levels-1))


@lru_cache(maxsize=256)
def uniform_error_bound(curve, intervals):
    """Bound the same uniform chords used by the existing composite executor."""
    start,end=domain(curve);spans=bernstein_spans(curve);worst=0.
    samples=list(curve.points(start+(end-start)*i/intervals for i in range(intervals+1)))
    for i,(p,q) in enumerate(zip(samples,samples[1:])):
        lo=start+(end-start)*i/intervals;hi=start+(end-start)*(i+1)/intervals
        for a,b,controls in spans:
            if b<=lo or a>=hi:continue
            right=min(1.,(hi-a)/(b-a));left=max(0.,(lo-a)/(b-a))
            section=controls
            if right<1.:section=_split(section,right)[0]
            if left>0.:section=_split(section,left/right)[1]
            worst=max(worst,_tight_chord_bound(section,(p.x,p.y),(q.x,q.y)))
    return worst


def flatten_curve(curve, tolerance, max_points, minimum_segments=64):
    """Subdivide exact library-converted spans until hull error fits budget."""
    start,end=domain(curve);points=[];maximum=0.
    def append(p):
        if len(points)>=max_points:
            raise CurvePrecisionError(f'曲线在{max_points}点预算内无法达到离散精度要求')
        points.append(p)
    def visit(a,b,controls,depth=0):
        nonlocal maximum
        p,q=_xy(controls[0]),_xy(controls[-1]);error=_hull_error(controls,p,q)
        if error>tolerance:error=_tight_chord_bound(controls,p,q)
        if error<=tolerance and b-a<=(end-start)/minimum_segments*(1+1e-12):
            maximum=max(maximum,error);append(q);return
        if depth>=32:raise CurvePrecisionError('曲线离散未在有限细分内收敛')
        left,right=_split(controls,.5);middle=(a+b)/2
        visit(a,middle,left,depth+1);visit(middle,b,right,depth+1)
    for a,b,controls in bernstein_spans(curve):
        p=_xy(controls[0])
        if not points:append(p)
        elif math.dist(points[-1],p)>max(1e-9,tolerance*1e-6):
            raise CurvePrecisionError('不连续样条不能拼成一条连续预览路径')
        visit(a,b,controls)
    return points,maximum
