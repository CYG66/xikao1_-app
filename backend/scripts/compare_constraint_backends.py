"""Offline production-IR comparison; uses a real isolated SolveSpace worker."""
import argparse
from copy import deepcopy
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import time

from scripts.local_dev import ROOT,isolated_environment


def measured_checks(kind, before, after):
    """Independent analytic checks for this fixed comparison inventory."""
    a,b=after[:2]
    checks={'identity':[(g['id'],g['type']) for g in after]==[(g['id'],g['type']) for g in before],
            'reference_unchanged':a==before[0], 'non_target_unchanged':after[2:]==before[2:]}
    if kind in {'concentric','center_distance','equal_radius'}:
        checks['target_center_preserved' if kind=='equal_radius' else 'target_radius_preserved']=(
            b['center']==before[1]['center'] if kind=='equal_radius' else b['radius']==before[1]['radius'])
        if kind=='equal_radius':checks['relation']=abs(a['radius']-b['radius'])<1e-5
        else:
            distance=math.dist([a['center'][k] for k in ('x','y')],[b['center'][k] for k in ('x','y')])
            checks['relation']=abs(distance-(0 if kind=='concentric' else 3000))<.01
    elif kind in {'parallel','perpendicular'}:
        def direction(g):return [g['end'][k]-g['start'][k] for k in ('x','y')]
        u,v=direction(a),direction(b);old=direction(before[1]);den=math.hypot(*u)*math.hypot(*v)
        checks['length']=abs(math.hypot(*v)-math.hypot(*old))<.01
        checks['center']=all(abs((b['start'][k]+b['end'][k])-(before[1]['start'][k]+before[1]['end'][k]))<.01 for k in ('x','y'))
        checks['relation']=abs(u[0]*v[1]-u[1]*v[0] if kind=='parallel' else u[0]*v[0]+u[1]*v[1])/den<1e-5
    elif kind=='equal_size':
        def size(g):return [max(p[k] for p in g['vertices'])-min(p[k] for p in g['vertices']) for k in ('x','y')]
        checks['relation']=all(abs(x-y)<.01 for x,y in zip(size(a),size(b)))
        checks['center']=all(abs(max(p[k] for p in b['vertices'])+min(p[k] for p in b['vertices'])
            -max(p[k] for p in before[1]['vertices'])-min(p[k] for p in before[1]['vertices']))<.01 for k in ('x','y'))
    return checks


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--native-python',type=Path,default=ROOT/'.local-dev/native-solvespace/Scripts/python.exe')
    args=parser.parse_args()
    if not args.native_python.is_file():parser.error('Run scripts/setup_native_solver.ps1 first, or supply --native-python')
    env,state=isolated_environment('constraint-backend-comparison',False)
    env['XLINE_SOLVESPACE_PYTHON']=str(args.native_python.resolve())
    os.environ.update(env)
    from app.cad_construction import execute_construction_plan
    from app.cad_constraint_solver import available_constraint_backends
    path=ROOT/'evaluations/fixtures/native_backend_comparison.json'
    cases=json.loads(path.read_text(encoding='utf-8'));rows=[]
    for case in cases:
        if case.get('witness'):
            p=case['witness']
            assert abs(math.hypot(p['x'],p['y'])-3)<1e-9
            assert abs(math.hypot(p['x']-5,p['y'])-4)<1e-9
        seed=deepcopy(case['plan']);seed['constraints']=[]
        initial=execute_construction_plan(seed)['geometries']
        for backend in ['builtin','solvespace']:
            plan=deepcopy(case['plan']);plan['constraint_backend']=backend;before=deepcopy(plan)
            started=time.perf_counter()
            try:
                result=execute_construction_plan(plan)
                checks=measured_checks(case['id'],initial,result['geometries'])
                if case['expectation']=='reject':checks={'must_reject':False}
                if case['id']=='coupled_feasible':
                    gs=result['geometries'];point=lambda g:[g['center'][k] for k in ('x','y')]
                    checks={'references_unchanged':gs[:2]==initial[:2],
                        'distance_A':abs(math.dist(point(gs[2]),point(gs[0]))-3000)<.01,
                        'distance_B':abs(math.dist(point(gs[2]),point(gs[1]))-4000)<.01}
                row={'case':case['id'],'backend':backend,'outcome':'solved','checks':checks,
                     'measured_passed':all(checks.values()),'geometries':result['geometries'],
                     'solver_report':result['constraint_solve']}
            except Exception as exc:
                row={'case':case['id'],'backend':backend,'outcome':'rejected','error_type':type(exc).__name__,
                     'error':str(exc),'error_code':getattr(exc,'code',None),'details':getattr(exc,'details',None)}
            row.update(expectation=case['expectation'],input_unchanged=plan==before,seconds=time.perf_counter()-started)
            rows.append(row)
    summary={'capabilities':available_constraint_backends(),'cases':len(cases),'runs':len(rows),
      'per_backend':{b:{'simple_measured_passed':sum(r.get('measured_passed',False) for r in rows if r['backend']==b and r['expectation']=='solved'),
                       'simple_total':sum(r['expectation']=='solved' for r in rows if r['backend']==b),
                       'fallback_cases':[r['case'] for r in rows if r['backend']==b and (r.get('solver_report') or {}).get('builtin_fallback_constraint_ids')],
                       'coupled_feasible_outcome':next(r['outcome'] for r in rows if r['backend']==b and r['case']=='coupled_feasible'),
                       'coupled_feasible_measured_passed':next(r.get('measured_passed',False) for r in rows if r['backend']==b and r['case']=='coupled_feasible'),
                       'conflicting_outcome':next(r['outcome'] for r in rows if r['backend']==b and r['case']=='conflicting')}
                     for b in ['builtin','solvespace']},
      'input_fixture_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
      'source_files':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [ROOT/'app/cad_constraint_solver.py',ROOT/'app/native_constraint_worker.py',Path(__file__)]},
      'native_environment':subprocess.check_output([str(args.native_python),'-m','pip','freeze'],text=True),
      'all_inputs_unchanged':all(r['input_unchanged'] for r in rows),
      'limitations':['SolveSpace jointly solves centre-only constraint groups; mixed constraint kinds remain pairwise.',
                      'equal_size is an explicitly reported builtin fallback, not a native result.',
                      'No model calls, physical execution, or arbitrary-CAD success-rate claim.']}
    (state/'results.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
    (state/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'directory':str(state),**summary},ensure_ascii=False,indent=2))
    expected_ok=all(r.get('measured_passed',False) and r['input_unchanged'] for r in rows if r['expectation']=='solved')
    expected_ok=expected_ok and all(r['outcome']=='rejected' for r in rows if r['expectation']=='reject')
    expected_ok=expected_ok and all(r.get('measured_passed',False) for r in rows if r['backend']=='solvespace' and r['expectation']=='known_feasible_boundary')
    return 0 if expected_ok else 1


if __name__=='__main__':raise SystemExit(main())
