"""Opt-in read-only verification planner with an experimental evidence gate.

Semantic completeness is a model hypothesis. Tool measurements are facts.
Only the explicit experimental gate may combine both for formal delivery.
"""
from copy import deepcopy
import hashlib
import json
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from .cad_candidate_state import geometry_evidence_hash
from .cad_geometry_measurements import circle_facts, rectangle_frame, ordered_straight_path
from .cad_precision import ACCEPTANCE_MM


PRIMITIVE_TOOLS={
    'circle':{'fields':['center_x','center_y','radius'],'verified_properties':['closed','native_circle']},
    'rectangle':{'fields':['min_x','min_y','width','height'],
                 'verified_properties':['axis_aligned','closed','valid_rectangle']},
    'line':{'fields':['start_x','start_y','end_x','end_y'],'verified_properties':[]}}
RELATION_TOOLS={
    'inside':{'subject_order':'inner,outer','subject_tools':['circle','rectangle'],'executor':'cad_relation_acceptance._inside'},
    'concentric':{'subject_order':'symmetric','subject_tools':['circle','rectangle'],'executor':'region_center_distance'},
    'independent_closed':{'subject_order':'symmetric','subject_tools':['circle','rectangle'],
        'executor':'distinct_bound_entities_and_measured_closed_primitives','meaning':'Different CAD objects, each closed; contact is allowed.'},
    'separate_closed':{'subject_order':'symmetric','subject_tools':['circle','rectangle'],'executor':'analyze_geometry_topology',
        'meaning':'Stronger topological separation, two disconnected closed components; not merely distinct object identity.'},
    'creation_before':{'subject_order':'earlier,later','subject_tools':['circle','rectangle','line'],
        'executor':'completed_construction_step_query','scope':'backend_creation_order_not_device_drawing'},
    'interiors_disjoint':{'subject_order':'symmetric','subject_tools':['circle','rectangle'],'executor':'cad_relation_acceptance._disjoint'}}
INVENTORY_PROPERTIES=['one_to_one_binding','no_missing_objects','no_extra_objects']
FIELDS={tool:spec['fields'] for tool,spec in PRIMITIVE_TOOLS.items()}


def tool_capabilities():
    """Shared description of existing verification tools, not a new executor."""
    return deepcopy({'schema':'cad.verification-tools.v1','scope':'independent_creation_verification',
        'units':'mm','tolerance_mm':ACCEPTANCE_MM,'primitives':PRIMITIVE_TOOLS,
        'relations':RELATION_TOOLS,'automatic_checks':{
            'inventory':{'verified_properties':INVENTORY_PROPERTIES,
                'scope':'candidate.geometries',
                'enumeration':'Every supplied geometry record, including unsupported types, unselected records and annotation-role records; none filtered out.',
                'boundary':'No-extra applies to this candidate geometry snapshot, not UI overlays or entities outside the supplied array. It does not measure text content.',
                'condition':'All object checks pass with one-to-one binding, no unbound obligations and no unexplained objects.'}},
        'boundary':'Other construction/edit contracts may support more; this catalog only describes the independent verifier.'})


class SourceFragment(BaseModel):
    model_config=ConfigDict(extra='forbid')
    source_id: str = Field(min_length=1)
    quote: str = Field(min_length=1,description='一个连续、逐字摘录的原文片段；不可拼接分散文字或改写数字单位。')


class SourceReference(BaseModel):
    model_config=ConfigDict(extra='forbid',json_schema_extra={'oneOf':[
        {'required':['source_id','quote'],'properties':{'source_id':{'type':'string'},'quote':{'type':'string'},'source_refs':{'type':'null'}}},
        {'required':['source_refs'],'properties':{'source_refs':{'type':'array','minItems':1},'source_id':{'type':'null'},'quote':{'type':'null'}}}]})
    source_id: str | None = Field(default=None,min_length=1)
    quote: str | None = Field(default=None,min_length=1,description='仅用于一段连续原文；多个分散依据改用source_refs。')
    source_refs: list[SourceFragment] | None = Field(default=None,min_length=1,max_length=12,
        description='分散或跨轮次的依据分别引用，每项给真实source_id和连续原文quote。与顶层source_id/quote二选一。')

    @model_validator(mode='after')
    def one_reference_form(self):
        if self.source_refs is not None:
            if self.source_id is not None or self.quote is not None:
                raise ValueError('use source_refs OR source_id/quote, never both')
        elif self.source_id is None or self.quote is None:
            raise ValueError('source_id/quote or source_refs is required')
        return self


class Obligation(SourceReference):
    requirement_id: str = Field(min_length=1,description='本验收计划内唯一对象标识；relations.subjects必须逐字使用这里声明的标识，不能另用角色别名。')
    tool: Literal['circle','rectangle','line']
    expected_mm: dict[str,float]


class VerificationPlan(BaseModel):
    model_config=ConfigDict(extra='forbid')
    schema_version: Literal['cad.independent-verification.v1']
    obligations: list[Obligation] = Field(max_length=12)
    unsupported_requirements: list[str]
    semantic_coverage: Literal['complete','partial']
    relations: list['Relation'] = Field(default_factory=list,max_length=20)


class Relation(SourceReference):
    kind: Literal['inside','concentric','independent_closed','separate_closed','interiors_disjoint','creation_before']
    subjects: list[str] = Field(min_length=2,max_length=2,description='两个不同的已声明obligations.requirement_id，按关系顺序填写；不可使用生成计划ID或未声明别名。')


VerificationPlan.model_rebuild()


class ResolvedUnknown(SourceReference):
    requirement: str = Field(min_length=1)
    evidence_refs: list[str] = Field(min_length=1,max_length=20)


class UnknownSourceReview(SourceReference):
    requirement: str = Field(min_length=1,description='逐字复制原unsupported_requirements中的一项。')
    classification: Literal['not_requested','requested_unverified']
    rationale: str = Field(min_length=1,description='依据完整原文解释该项是否被要求；不得把缺证据或无法执行当作未要求。')


class CoverageAudit(BaseModel):
    model_config=ConfigDict(extra='forbid')
    verdict: Literal['complete','incomplete']
    missing_requirements: list[str]
    unsupported_claims: list[str]
    required_relations: list[Relation] = Field(max_length=20)
    resolved_unknowns: list[ResolvedUnknown] = Field(default_factory=list,max_length=12)
    unknown_reviews: list[UnknownSourceReview] = Field(default_factory=list,max_length=12)


def planning_messages(ledger):
    sources=[{'source_id':s['source_id'],'text':s['text']} for s in ledger['sources']]
    return [{'role':'system','content':
        '你是独立CAD验收Agent。仅依据用户原文和有效历史要求规划检查，不查看生成计划或候选数值。'
        '为每个独立对象建立验收义务，引用真实source_id及原文quote。使用毫米填写expected_mm，坐标单位按用户要求换算。'
        '来源引用二选一：一段连续原文用source_id/quote；多个分散依据用source_refs数组，每段单列source_id和逐字quote。'
        '共同位置、局部尺寸或跨轮补参不相邻时分别引用，禁止把它们拼接成一个quote。可直接引用包含中间文字的完整连续长句。'
        '圆用circle；轴平行矩形用rectangle（由中心推算左下角）；线段用line。每个对象必须填写工具的所有字段。'
        '后端会将义务一一绑定到不同真实图元，并拒绝遗漏或多余图元，因此对象数量与无额外辅助图元无需另造工具。'
        'rectangle同时核验轴平行、有效闭合；circle核验原生闭合圆；这些是单对象属性，不代替对象间关系。'
        'relations引用两个对象的requirement_id：inside内对象在前、外对象在后；concentric中心相同；'
        'independent_closed表示不同CAD对象各自闭合，允许接触；separate_closed更强，表示闭合轮廓拓扑分离；'
        'interiors_disjoint只要求内部不重叠，可边界接触。不要将独立对象自动解释成互不接触。'
        'creation_before表示后端成功创建图元的先后顺序，前对象在前、后对象在后；来源要求先后时必须检查。'
        '它不证明设备喷绘／走线顺序，设备顺序要求仍须保留未知。内外嵌套、共同中心及对象关系须显式列出。'
        '不能把不支持的要求偷偷省略。其他关系、曲线、非轴平行矩形、多步编辑等本轮工具不能完整检验的要求'
        '列入unsupported_requirements并标记partial。重复数字或表达不明也保留未知。'
        'semantic_coverage是你的解释声明，不是数学证明。不要输出通过结论或实际测量值，只输出符合schema的JSON。'},
        {'role':'user','content':json.dumps({'sources':sources,'measurement_tools':tool_capabilities(),
            'output_schema':VerificationPlan.model_json_schema()},ensure_ascii=False)}]


def _source_evidence(item,ledger):
    from .cad_requirement_ledger import bind_source_fragments
    refs=item.get('source_refs') or [{'source_id':item['source_id'],'quote':item['quote']}]
    try:
        fragments=bind_source_fragments(ledger,refs)
    except ValueError as exc:
        if hasattr(exc,'diagnostic'):
            exc.diagnostic.update({k:item[k] for k in ('requirement_id','kind','requirement') if k in item})
        raise
    if item.get('source_refs'):return {'fragments':fragments}
    return {k:fragments[0][k] for k in ('start','end','text')}


def _source_identity(item):
    if item.get('source_id'):return {'source_id':item['source_id']}
    return {'source_ids':list(dict.fromkeys(r['source_id'] for r in item['source_refs']))}


class PlanReferenceError(ValueError):
    def __init__(self,code,diagnostic):
        super().__init__(code)
        self.reference_diagnostic=diagnostic


def parse_plan(payload,ledger):
    plan=VerificationPlan.model_validate(payload).model_dump(mode='json',exclude_none=True)
    ids=[o['requirement_id'] for o in plan['obligations']]
    if len(ids)!=len(set(ids)):
        raise PlanReferenceError('duplicate_requirement_id',{'declared_requirement_ids':ids,
            'duplicate_ids':sorted({v for v in ids if ids.count(v)>1})})
    import math
    for o in plan['obligations']:
        o['source_evidence']=_source_evidence(o,ledger)
        if set(o['expected_mm'])!=set(FIELDS[o['tool']]):raise ValueError('incomplete_measurement_parameters')
        if any(not math.isfinite(v) for v in o['expected_mm'].values()):raise ValueError('nonfinite_expectation')
        if any(o['expected_mm'][k]<=0 for k in ['radius','width','height'] if k in o['expected_mm']):raise ValueError('nonpositive_expectation')
    invalid=[]
    for index,relation in enumerate(plan['relations']):
        _source_evidence(relation,ledger)
        if (len(set(relation['subjects']))!=2 or not set(relation['subjects'])<=set(ids)):
            invalid.append({'path':f'relations[{index}].subjects','subjects':relation['subjects'],
                'undeclared_ids':sorted(set(relation['subjects'])-set(ids)),
                'distinct_subjects_required':len(set(relation['subjects']))!=2})
    if invalid:
        raise PlanReferenceError('unbound_relation',{'declared_requirement_ids':ids,'invalid_relations':invalid})
    return plan


def _reference_repair_body(payload):
    """Only identifier spelling may change, never the requested checks."""
    body=VerificationPlan.model_validate(payload).model_dump(mode='json',exclude_none=True)
    for obligation in body['obligations']:obligation.pop('requirement_id')
    for relation in body['relations']:relation.pop('subjects')
    return body


def _creation_order(pair,execution_evidence,geometries):
    """Query executor-completed events, never infer order from entity IDs."""
    evidence=execution_evidence or {}
    if (evidence.get('authority')!='deterministic_construction_executor'
            or evidence.get('scope')!='backend_creation_order_not_device_drawing'
            or evidence.get('geometry_hash')!=geometry_evidence_hash(geometries)):
        return None,{'reason':'missing_or_stale_execution_evidence'}
    ordinals=[]
    for geometry in pair:
        events=[e for e in evidence.get('completed_steps',[]) if geometry['id'] in e['created_geometry_ids']]
        if len(events)!=1:return None,{'reason':'creation_origin_not_unique'}
        ordinals.append(events[0]['ordinal'])
    if ordinals[0]==ordinals[1]:return None,{'reason':'same_step_no_interobject_order_evidence','creation_ordinals':ordinals}
    return ordinals[0]<ordinals[1],{'creation_ordinals':ordinals,
        'scope':'backend_creation_order_not_device_drawing'}


def measure(plan,geometries,ledger,*,execution_evidence=None):
    """Query actual objects, measure with existing tools, bind one-to-one."""
    from scipy.optimize import linear_sum_assignment
    import numpy as np
    measured=[]
    for g in geometries:
        if g.get('type')=='circle':
            f=circle_facts(g);tool='circle';values=dict(zip(FIELDS[tool],[*f['center_mm'],f['radius_mm']]))
        elif (frame:=rectangle_frame(g)) is not None:
            tool='rectangle';values=dict(zip(FIELDS[tool],frame))
        elif g.get('type')=='line':
            # Resolve the delivered direction using the existing path query.
            f=ordered_straight_path([g],[g['start']['x'],g['start']['y']])
            tool='line';values=dict(zip(FIELDS[tool],[*f['points_mm'][0],*f['points_mm'][-1]]))
        else:
            measured.append({'geometry_ids':[g['id']],'tool':'unsupported','values':{}});continue
        measured.append({'geometry_ids':[g['id']],'tool':tool,'values':values})
    checks=[];unbound=[];used=set();bound={}
    for tool in FIELDS:
        obligations=[o for o in plan['obligations'] if o['tool']==tool]
        actual=[(i,m) for i,m in enumerate(measured) if m['tool']==tool]
        if not obligations:continue
        if not actual:
            unbound.extend(o['requirement_id'] for o in obligations);continue
        def discrepancy(o,m):
            vals=m['values'];expected=o['expected_mm']
            errors=[abs(vals[k]-v) for k,v in expected.items()]
            if tool=='line':
                reverse=dict(zip(FIELDS[tool],[vals['end_x'],vals['end_y'],vals['start_x'],vals['start_y']]))
                errors=min(errors,[abs(reverse[k]-v) for k,v in expected.items()],key=max)
            return max(errors)
        cost=np.array([[discrepancy(o,m) for _,m in actual] for o in obligations])
        rows,cols=linear_sum_assignment(cost);assigned=set()
        for r,c in zip(rows,cols):
            o=obligations[r];index,m=actual[c];used.add(index);assigned.add(r)
            bound[o['requirement_id']]=geometries[index]
            checks.append({'requirement_id':o['requirement_id'],**_source_identity(o),
                'source_evidence':o['source_evidence'],'geometry_ids':m['geometry_ids'],
                'tool':tool,'expected_mm':o['expected_mm'],'actual_mm':m['values'],
                'maximum_error_mm':float(cost[r,c]),'tolerance_mm':ACCEPTANCE_MM,
                'status':'passed' if cost[r,c]<=ACCEPTANCE_MM else 'failed','authority':'backend_measured_geometry'})
        unbound.extend(o['requirement_id'] for i,o in enumerate(obligations) if i not in assigned)
    unexplained=[m['geometry_ids'] for i,m in enumerate(measured) if i not in used]
    from .cad_relation_acceptance import _region,_inside,_disjoint
    from .agent_skills import analyze_geometry_topology
    for relation in plan.get('relations',[]):
        pair=[bound.get(s) for s in relation['subjects']];valid=False;details={}
        if all(pair):
            regions=[_region(g) for g in pair];kind=relation['kind']
            if kind=='inside' and all(regions):valid=_inside(*regions,ACCEPTANCE_MM)
            elif kind=='interiors_disjoint' and all(regions):valid=_disjoint(*regions,ACCEPTANCE_MM)
            elif kind=='concentric' and all(regions):
                import math
                centers=[r[1] if r[0]=='circle' else (r[1][0]+r[1][2]/2,r[1][1]+r[1][3]/2) for r in regions]
                details['center_distance_mm']=math.dist(*centers);valid=details['center_distance_mm']<=ACCEPTANCE_MM
            elif kind=='separate_closed':
                details=analyze_geometry_topology(pair,tolerance_mm=ACCEPTANCE_MM)
                valid=(details.get('ok') is True and details.get('closed_loop_count')==2
                       and details.get('disconnected_component_count')==2)
            elif kind=='independent_closed':
                valid=(pair[0]['id']!=pair[1]['id'] and all(regions))
                details={'distinct_geometry_ids':pair[0]['id']!=pair[1]['id'],
                    'closed_primitive_count':sum(r is not None for r in regions),'contact_allowed':True}
            elif kind=='creation_before':
                valid,details=_creation_order(pair,execution_evidence,geometries)
        checks.append({'tool':relation['kind'],**_source_identity(relation),
            **({'quote':relation['quote']} if relation.get('quote') else {'source_refs':deepcopy(relation['source_refs'])}),
            'source_evidence':_source_evidence(relation,ledger),
            'subjects':relation['subjects'],'geometry_ids':[g['id'] for g in pair if g],
            'status':'passed' if valid else 'unverified' if valid is None else 'failed',
            'measurements':details,'authority':'backend_measured_geometry'})
    satisfied=bool(checks and all(c['status']=='passed' for c in checks) and not unbound and not unexplained
                   and not plan['unsupported_requirements'] and plan['semantic_coverage']=='complete')
    from collections import Counter
    geometry_hash=geometry_evidence_hash(geometries)
    inventory_snapshot={'scope':'candidate.geometries','geometry_hash':geometry_hash,
        'raw_geometry_count':len(geometries),'bound_geometry_count':len(used),
        'raw_type_counts':dict(Counter(str(g.get('type') or 'unknown') for g in geometries)),
        'excluded_geometry_count':0,'unbound_requirement_ids':list(unbound),
        'unexplained_geometry_ids':[gid for ids in unexplained for gid in ids],
        'unsupported_geometry_ids':[gid for m in measured if m['tool']=='unsupported' for gid in m['geometry_ids']]}
    return {'schema':'cad.independent-verification-evidence.v1','mode':'shadow',
        'status':'compiled_checks_satisfied' if satisfied else 'not_satisfied_or_incomplete',
        'formal_delivery_authorized':False,'semantic_coverage_authority':'independent_model_interpretation',
        'source_revision':ledger['revision_sha256'],'source_sha256':hashlib.sha256(json.dumps(ledger['sources'],sort_keys=True,ensure_ascii=False).encode()).hexdigest(),
        'geometry_hash':geometry_hash,'inventory_snapshot':inventory_snapshot,'plan':deepcopy(plan),'object_query':measured,
        'checks':checks,'unbound_requirements':unbound,'unexplained_geometry_ids':unexplained,
        **({'execution_evidence':deepcopy(execution_evidence)} if execution_evidence is not None else {})}


def run(ledger,geometries,model,*,execution_evidence=None):
    """Plan checks; allow one model correction of invalid internal references."""
    correction=None
    try:
        messages=planning_messages(ledger)
        payload=model(messages)
        try:
            plan=parse_plan(payload,ledger)
        except PlanReferenceError as exc:
            correction={'original_plan':deepcopy(payload),'diagnostic':exc.reference_diagnostic,'status':'requested'}
            repaired=model([*messages,{'role':'assistant','content':json.dumps(payload,ensure_ascii=False)},
                {'role':'user','content':json.dumps({'error':str(exc),'reference_diagnostic':exc.reference_diagnostic,
                    'instruction':'请依据原始要求纠正计划内部引用，并返回完整JSON。只允许修改obligations.requirement_id及relations.subjects；'
                    '标识必须唯一，关系引用必须对应声明对象，方向必须忠实于原文。不得删除、增添或重排义务和关系，'
                    '不得修改来源、工具、数值、关系类型、未知要求或覆盖声明。没有可确定的对应关系则保持失败，不要猜测。'
                    '这是唯一一次引用纠正机会；后端仍将重新校验全部来源、合同和实际几何。'},ensure_ascii=False)}])
            correction['corrected_plan']=deepcopy(repaired)
            if _reference_repair_body(payload)!=_reference_repair_body(repaired):
                raise ValueError('reference_correction_changed_checks')
            plan=parse_plan(repaired,ledger)
            correction['status']='references_validated'
        report=measure(plan,geometries,ledger,execution_evidence=execution_evidence)
        if correction:report['reference_correction']=correction
        return report
    except (ValueError,TypeError,KeyError,RuntimeError) as exc:
        if correction:correction['status']='failed'
        return {'schema':'cad.independent-verification-evidence.v1','mode':'shadow',
                'status':'unavailable','formal_delivery_authorized':False,
                **({'reference_correction':correction} if correction else {}),
                'error':{'type':type(exc).__name__,'message':str(exc),
                    **({'reference_diagnostic':exc.reference_diagnostic} if isinstance(exc,PlanReferenceError) else {}),
                    **({'source_diagnostic':exc.diagnostic} if hasattr(exc,'diagnostic') else {})}}


def _checks_satisfied(report):
    checks=report.get('checks') or []
    return bool(checks and all(c.get('status')=='passed' for c in checks)
        and not report.get('unbound_requirements') and not report.get('unexplained_geometry_ids'))


def _coverage_evidence(report):
    """Index only executed, passing facts; never turn a catalog into proof."""
    evidence=[]
    for index,check in enumerate(report.get('checks',[])):
        if check.get('status')!='passed':continue
        tool=check['tool']
        properties=([*FIELDS[tool],*PRIMITIVE_TOOLS[tool]['verified_properties']]
                    if tool in FIELDS else [tool])
        evidence.append({'evidence_id':f'check:{index}','tool':tool,
            'requirement_ids':([check['requirement_id']] if 'requirement_id' in check else check['subjects']),
            **{k:deepcopy(check[k]) for k in ('source_id','source_ids','source_evidence','quote','source_refs') if k in check},
            'verified_properties':properties})
    if _checks_satisfied(report):
        evidence.append({'evidence_id':'inventory','tool':'object_inventory',
            **deepcopy(report.get('inventory_snapshot') or {}),
            'requirement_ids':[o['requirement_id'] for o in report['plan']['obligations']],
            'verified_properties':list(INVENTORY_PROPERTIES),
            'counts_by_tool':{tool:sum(o['tool']==tool for o in report['plan']['obligations']) for tool in FIELDS}})
    return evidence


def audit_coverage(report,ledger,model,*,geometries=None):
    """Audit source against planned requirements and executed tool guarantees.

    No generator rationale or candidate numbers enter this model context.
    The evidence index describes only checks already run by the backend;
    source quotes alone never establish semantic coverage.
    """
    result=deepcopy(report)
    # A semantic "unsupported" claim may be a mistaken view of the catalog.
    # Review it only when the actual mathematics and inventory already pass.
    if not _checks_satisfied(result):return result
    evidence=_coverage_evidence(report)
    result['coverage_evidence']=evidence
    messages=[{'role':'system','content':
        '你是验收要求遗漏审查员。独立逐句阅读用户原文，再检查验收计划是否完整、忠实。'
        '检查每个对象、数量、尺寸、单位、位置、角色归属及关系。原文quote覆盖整句话不代表这些语义被检查。'
        'compiled_evidence是后端已经执行的检查索引，不是模型自报通过；只可依据其中verified_properties认定工具保障。'
        'inventory证明义务与实际对象一一绑定、数量恰好且无多余图元；无需让规划器另造数量工具。'
        'inventory带scope=candidate.geometries时，raw_geometry_count和raw_type_counts统计该数组全部图元，'
        '包括不支持类型、未选中和annotation角色图元，不按三类测量工具过滤。counts_by_tool只是义务分类，不是遍历范围。'
        '几何摘要标识同一实测快照；unexplained_geometry_ids或unsupported_geometry_ids非空时不能声称无额外图元。'
        '清单通过且原始类型仅为已要求的图元时，可证明当前数组没有额外文字或尺寸标注图元，'
        '无需另造文本测量器；这不证明文本内容正确，也不证明网页标签或数组外原始文件内容不存在。'
        '没有明确scope的旧证据不得自动扩展为上述全数组保证。'
        'rectangle检查min_x/min_y/width/height，同时证明轴平行、有效且闭合；circle证明原生闭合圆；line检查两端点。'
        '对象数量和不要额外辅助图元，可由各对象义务及inventory联合覆盖；单对象闭合由对应工具核验。'
        '对象之间的inside、concentric、independent_closed、separate_closed、interiors_disjoint和creation_before须有对应检查；'
        '单个对象闭合不证明两个对象拓扑分离，不能只凭引用整句或尺寸字段认定覆盖关系。'
        '独立闭合对象用independent_closed：不同图元且各自闭合，不禁止边界接触。'
        'separate_closed才额外要求拓扑分离。额外检查已经通过本身不构成无依据假设，不应仅因多测了一项就拒绝正确候选；'
        '但不得把额外假设当成用户要求，不能用额外检查替代原文要求，额外检查失败也不能直接忽略。'
        '原文要求创建先后时用creation_before，后端将查询实际完成步骤；最终几何、模型计划或图元ID大小都不能证明顺序。'
        '它只证明CAD构造顺序，不证明小车实际绘制顺序，后者不能擅自宣称已满足。'
        'required_relations必须逐条列出原文要求的全部受支持对象间关系，包含计划已有以及你认为隐含满足的关系；'
        '每条给真实source_id、逐字quote、两个已有requirement_id和目录内kind。后端会实际测量，不能因尺寸看来满足就省略。'
        '一段来源用source_id/quote；不相邻或跨轮来源用source_refs逐段列出，不能把分散文字拼成quote。'
        '缺少的关系可由required_relations补查，不必仅为此判incomplete；缺对象、错误数值或其他无法补查的遗漏仍须列入问题。'
        '如果计划的unsupported_requirements其实由已执行保障覆盖，在resolved_unknowns中逐字填写该项requirement，'
        '引用原文source_id/quote及compiled_evidence的evidence_refs；不能仅删除未知。真正不支持的要求保留问题。'
        '若未知项由本次required_relations第i项补查，可引用required_relation:i（从0开始）；'
        '该引用只有实际补测通过后才生效，失败或缺证据不能解除未知。'
        '逐项核对unsupported_requirements是否真是用户要求，不能把未指定的自由选择误作缺失要求。'
        'unknown_reviews用于来源判断：not_requested表示通读全部有效原文后确认用户未要求此项，'
        '必须逐字填写requirement、引用相关原文并解释rationale；组间先后不自动规定组内所有对象的相互顺序。'
        'requested_unverified表示原文确有要求但缺少可用证据，该项继续阻止交付；不能因执行困难改判not_requested。'
        '确有要求且已有证据或可补测时，改用resolved_unknowns引用实测或required_relation:i，不与unknown_reviews重复处理同一项。'
        '未要求是独立模型的来源解释，不是几何测量结论；不能删除已有对象义务、关系检查或覆盖实际缺失要求。'
        'complete表示原计划加本次补查要求在语义上覆盖原文，不表示关系已通过；最终以实际工具结果为准。'
        '漏掉任何要求、错误单位、错误对象、擅自假设或实际工具无法核验的要求均判incomplete。'
        '不判断实际图形是否通过。只输出符合schema的JSON；complete必须两个问题列表为空。'},
        {'role':'user','content':json.dumps({'sources':ledger['sources'],'verification_plan':report['plan'],
            'measurement_tools':tool_capabilities(),'compiled_evidence':evidence,
            'output_schema':CoverageAudit.model_json_schema()},ensure_ascii=False)}]
    try:
        audit=CoverageAudit.model_validate(model(messages)).model_dump(mode='json',exclude_none=True)
        result['coverage_audit']=audit
        plan=deepcopy(report['plan'])
        refs={e['evidence_id'] for e in evidence}
        resolved=set()
        for item in audit['resolved_unknowns']:
            item['source_evidence']=_source_evidence(item,ledger)
            if item['requirement'] not in plan['unsupported_requirements']:
                raise ValueError('unbound_unknown_resolution')
            resolved.add(item['requirement'])
        reviewed=set()
        for item in audit['unknown_reviews']:
            if (item['requirement'] not in plan['unsupported_requirements']
                    or item['requirement'] in reviewed or item['requirement'] in resolved):
                raise ValueError('unbound_or_conflicting_unknown_review')
            item['source_evidence']=_source_evidence(item,ledger)
            item['authority']='independent_model_source_interpretation'
            reviewed.add(item['requirement'])
            if item['classification']=='not_requested':resolved.add(item['requirement'])
        plan['unsupported_requirements']=[r for r in plan['unsupported_requirements'] if r not in resolved]
        additions=[]
        for relation in audit['required_relations']:
            if relation not in plan['relations']:
                additions.append(relation);plan['relations'].append(relation)
        for obligation in plan['obligations']:obligation.pop('source_evidence',None)
        # Revalidate every source and reference, including the supplemental
        # relations. Model-invented refs never reach a geometry query.
        plan=parse_plan(plan,ledger)
        complete=(audit['verdict']=='complete' and not audit['missing_requirements'] and not audit['unsupported_claims'])
        if complete:plan['semantic_coverage']='complete'
        if additions or resolved or report['plan']['semantic_coverage']!=plan['semantic_coverage']:
            if geometries is None or geometry_evidence_hash(geometries)!=report.get('geometry_hash'):
                raise ValueError('supplement_requires_same_geometry_snapshot')
            if report.get('source_revision')!=ledger['revision_sha256']:
                raise ValueError('supplement_requires_same_source_revision')
            result=measure(plan,geometries,ledger,execution_evidence=report.get('execution_evidence'))
            if report.get('reference_correction'):
                result['reference_correction']=deepcopy(report['reference_correction'])
            result['coverage_audit']=audit
            result['coverage_evidence']=_coverage_evidence(result)
            result['verification_plan_before_supplement']=deepcopy(report['plan'])
            result['supplemental_relations']=additions
            result['resolved_unknowns']=audit['resolved_unknowns']
            result['unknown_source_reviews']=deepcopy(audit['unknown_reviews'])
        aliases={}
        for index,relation in enumerate(audit['required_relations']):
            check_index=len(plan['obligations'])+plan['relations'].index(relation)
            if result['checks'][check_index]['status']=='passed':
                aliases[f'required_relation:{index}']=f'check:{check_index}'
        refs.update(e['evidence_id'] for e in result['coverage_evidence'])
        refs.update(aliases)
        for item in audit['resolved_unknowns']:
            if not set(item['evidence_refs'])<=refs:raise ValueError('unbound_unknown_resolution')
        if aliases:result['supplemental_evidence_aliases']=aliases
        if not complete:
            result['status']='coverage_incomplete'
    except (ValueError,TypeError,KeyError,RuntimeError) as exc:
        result['coverage_audit']={'verdict':'unavailable','error':str(exc),
            **({'source_diagnostic':exc.diagnostic} if hasattr(exc,'diagnostic') else {})}
        result['status']='coverage_incomplete'
    return result


def adjudicate(interpretation,report):
    """Experimental gate: semantic audit AND measured facts, never model vote alone."""
    trial=interpretation.get('trial_result') or {};old=interpretation.get('acceptance_summary') or {}
    audit=report.get('coverage_audit') or {}
    if (interpretation.get('status')!='ready' or report.get('status')!='compiled_checks_satisfied'
            or audit.get('verdict')!='complete' or audit.get('missing_requirements') or audit.get('unsupported_claims')
            or report.get('geometry_hash')!=geometry_evidence_hash(trial.get('geometries') or [])
            or old.get('failed_checks') or trial.get('feasibility',{}).get('ok') is not True
            or trial.get('assertions',{}).get('ok') is not True
            or trial.get('constraint_solve',{}).get('verified') is not True):return False
    if any(c['tool']=='creation_before' for c in report['checks']):
        if report.get('execution_evidence')!=trial.get('execution_evidence'):return False
    for key in ['structure_validation','composition_validation','local_repair_validation']:
        value=interpretation.get(key) or {}
        if value.get('status') in {'failed','unverified','review_required'} or value.get('verified') is False:return False
    interpretation['legacy_acceptance_summary']=deepcopy(old)
    interpretation['acceptance_summary']={**old,'status':'passed','review_required':False,
        'requirement_coverage':'complete','unknown_requirements':[],'unverified_geometry_ids':[],
        'verified_checks':len(report['checks']),'source':'independent_agent_measured_and_audited'}
    report.update(mode='experimental_delivery',formal_delivery_authorized=True)
    return True
