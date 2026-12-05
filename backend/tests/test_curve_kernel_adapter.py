from copy import deepcopy
import math

import numpy as np
import pytest
from scipy.interpolate import BSpline
from shapely import points as shapely_points, distance
from shapely.geometry import LineString

from app.cad_curve_kernel import spline_curve, flatten_curve, uniform_error_bound, domain, CurvePrecisionError
from app.drawing_store import _sample_spline,preview_paths


def reference(curve, parameters):
    weights=np.array(curve.weights() or [1.]*curve.count)
    controls=np.array([[p.x,p.y] for p in curve.control_points])
    return BSpline(curve.knots(),controls*weights[:,None],curve.degree)(parameters)/BSpline(curve.knots(),weights,curve.degree)(parameters)[:,None]


@pytest.mark.parametrize('degree',[2,3,4,5])
@pytest.mark.parametrize('weighted',[False,True])
@pytest.mark.parametrize('periodic',[False,True])
def test_library_curve_preserves_knots_weights_and_domain_with_independent_error_check(degree,weighted,periodic):
    count=degree+4
    controls=tuple((i*270.,math.sin(i*1.7)*650) for i in range(count))
    weights=tuple(1.+(i%3)*.3 for i in range(count)) if weighted else ()
    knots=()
    if periodic:
        controls+=controls[:degree]
        if weights:weights+=weights[:degree]
        knots=tuple(range(len(controls)+degree+1))
    else:
        knots=tuple([0.]*(degree+1)+[.1,.4,.85]+[1.]*(degree+1))
    curve=spline_curve(controls,degree,knots,weights);start,end=domain(curve)
    ts=np.linspace(start,end,4097)
    actual=reference(curve,ts)
    calculated=np.array([[p.x,p.y] for p in curve.points(ts)])
    assert np.max(np.linalg.norm(calculated-actual,axis=1))<1e-8
    vertices,bound=flatten_curve(curve,.2,1000)
    assert bound<=.2 and len(vertices)<=1000
    assert float(np.max(distance(shapely_points(actual),LineString(vertices))))<=bound+1e-7
    if periodic:assert math.dist(vertices[0],vertices[-1])<1e-8


def test_rational_quarter_circle_keeps_analytic_radius_and_endpoints():
    c=spline_curve(((1000.,0.),(1000.,1000.),(0.,1000.)),2,(),(1.,math.sqrt(.5),1.))
    vertices,bound=flatten_curve(c,.2,1000)
    assert vertices[0]==pytest.approx((1000,0)) and vertices[-1]==pytest.approx((0,1000))
    points=np.array([(1000*math.cos(t),1000*math.sin(t)) for t in np.linspace(0,math.pi/2,8193)])
    assert float(np.max(distance(shapely_points(points),LineString(vertices))))<=bound+1e-7


@pytest.mark.parametrize('intervals',[8,32,128])
def test_uniform_bound_covers_s_shaped_intervals_without_midpoint_aliasing(intervals):
    c=spline_curve(((0.,0.),(0.,4000.),(4000.,-4000.),(4000.,0.)),3)
    vertices=[(p.x,p.y) for p in c.points(np.linspace(0,1,intervals+1))]
    observed=float(np.max(distance(shapely_points(reference(c,np.linspace(0,1,10001))),LineString(vertices))))
    assert 0<observed<=uniform_error_bound(c,intervals)+1e-8


def test_precision_budget_and_nonpositive_weight_boundary_are_explicit():
    c=spline_curve(((0.,0.),(0.,4000.),(4000.,4000.),(4000.,0.)),3)
    with pytest.raises(CurvePrecisionError,match='预算'):flatten_curve(c,1e-9,65)
    invalid=spline_curve(((0.,0.),(100.,200.),(300.,0.)),2,(),(1.,-1.,1.))
    with pytest.raises(CurvePrecisionError,match='正权重'):flatten_curve(invalid,.2,1000)


def test_existing_vertex_and_fit_point_precedence_and_closure_are_retained():
    for key in ['vertices','fit_points','fitPoints']:
        g={'type':'spline','closed':True,key:[{'x':0,'y':0},{'x':1000,'y':2000}],
           'control_points':[{'x':0,'y':0},{'x':9000,'y':9000}]}
        original=deepcopy(g)
        assert _sample_spline(g)==[[0,0],[1,2],[0,0]]
        assert g==original


def test_preview_periodic_and_shifted_knot_vector_keep_same_geometric_curve():
    g={'type':'spline','degree':3,'closed':True,'periodic':True,
       'control_points':[{'x':x,'y':y} for x,y in [(0,0),(3000,0),(3000,2000),(0,2000)]]}
    original=deepcopy(g);a=_sample_spline(g)
    controls=g['control_points']+g['control_points'][:3]
    explicit={**g,'control_points':controls,'knots':[i+20 for i in range(11)]}
    b=_sample_spline(explicit)
    assert LineString(a).hausdorff_distance(LineString(b))<1e-9
    assert a[0]==a[-1] and b[0]==b[-1] and g==original


@pytest.mark.parametrize('kind',['circle','arc','ellipse'])
def test_native_curve_preview_uses_same_precision_and_keeps_input(kind):
    g={'type':kind,'center':{'x':-1700,'y':2300},'radius':3000,
       'major_axis':{'x':4000,'y':3000},'ratio':.3}
    if kind=='arc':g.update(start_angle=17,end_angle=203)
    original=deepcopy(g)
    path=LineString(np.array(preview_paths({'lines':[g]})[0])*1000)
    if kind=='ellipse':
        t=np.linspace(0,math.tau,8193);theta=math.atan2(3000,4000)
        ref=np.array([[-1700+5000*math.cos(v)*math.cos(theta)-1500*math.sin(v)*math.sin(theta),
                       2300+5000*math.cos(v)*math.sin(theta)+1500*math.sin(v)*math.cos(theta)] for v in t])
    else:
        t=np.linspace(math.radians(17) if kind=='arc' else 0,math.radians(203) if kind=='arc' else math.tau,8193)
        ref=np.array([[-1700+3000*math.cos(v),2300+3000*math.sin(v)] for v in t])
    assert float(np.max(distance(shapely_points(ref),path)))<=.2+1e-7
    assert g==original


def test_native_large_circle_does_not_inherit_composite_1000_point_budget():
    from app.cad_precision import PREVIEW_POINT_BUDGET,COMPOSITE_POINT_BUDGET
    paths=preview_paths({'lines':[{'type':'circle','center':{'x':0,'y':0},'radius':200000}]})
    assert COMPOSITE_POINT_BUDGET==1000
    assert 1000<len(paths[0])<=PREVIEW_POINT_BUDGET
