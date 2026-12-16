"""Opt-in read-only verification planner with an experimental evidence gate.

Semantic completeness is a model hypothesis. Tool measurements are facts.
Only the explicit experimental gate may combine both for formal delivery.
"""
from copy import deepcopy
from collections import Counter
import hashlib
import json
from typing import Annotated, Literal
from .cad_requirement_ledger import SourceEvidenceError
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from .cad_candidate_state import geometry_evidence_hash
from .cad_geometry_measurements import circle_facts, rectangle_frame, ordered_straight_path
from .cad_precision import ACCEPTANCE_MM, ARC_ANGLE_TOLERANCE_DEG


PRIMITIVE_TOOLS={
    'arc':{'fields':['center_x','center_y','radius','start_x','start_y','end_x','end_y'],
           'required_fields':['radius'],'verified_properties':['native_arc'],
           'optional_fields_degrees':['sweep_degrees'],'angle_tolerance_degrees':ARC_ANGLE_TOLERANCE_DEG,
           'property_scope':'Native CCW locus. Ordered endpoints and sweep only when compared. No traversal guarantee.'},
    'astroid':{'fields':['center_x','center_y','radius'],'required_fields':['radius'],
               'verified_properties':['closed','astroid_identity','four_cusps'],
               'property_scope':'One closed polyline only. Radius is center-to-cusp distance. No orientation guarantee.'},
    'cardioid':{'fields':['width','height','cusp_x','cusp_y'],'required_fields':[],
                'verified_properties':['closed','cardioid_identity'],
                'property_scope':'One closed polyline only. Mathematical cardioid, not a generic heart. No cusp direction guarantee.'},
    'circle':{'fields':['center_x','center_y','radius'],'required_fields':['radius'],'verified_properties':['closed','native_circle']},
    'rectangle':{'fields':['min_x','min_y','width','height'],
                 'required_fields':['width','height'],
                 'verified_properties':['axis_aligned','closed','valid_rectangle','four_straight_sides','four_right_angles'],
                 'property_scope':'合并共线采样点后的有效闭合几何；不证明原始分段记录数量或构造算法。'},
    'line':{'fields':['start_x','start_y','end_x','end_y'],
            'required_fields':['start_x','start_y','end_x','end_y'],'verified_properties':[]}}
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
DIRECTIONS={prefix+direction:['circle','rectangle','line','repetition_measurement']
            for prefix in ('','direct_') for direction in ('left_of','right_of','above','below')}
CENTER_DIRECTIONS={'center_'+d:['circle','rectangle'] for d in DIRECTIONS if not d.startswith('direct_')}
PAIR_TOOLS={'externally_tangent':['circle','rectangle'],'internally_tangent':['circle'],
            'endpoint_connected':['line','rectangle','arc'],**DIRECTIONS,**CENTER_DIRECTIONS}
RELATION_GUIDANCE=(
    '两圆外切externally_tangent检查圆心距等于半径和，内切internally_tangent检查圆心距等于半径差绝对值且不同心。'
    '要求内外角色时另列inside，先内后外。若原文给出中心连线的方向向量，按单位向量和已知距离推导并核验中心坐标，'
    '不能只检查象限。方向关系先目标后参照，above/below/left_of/right_of要求整体包围盒分离，direct_还要求垂直方向中心对齐。'
    'center_前缀仅比较圆或矩形中心在相应轴的先后，如相切解的上方分支可用center_above逐对取证。'
    '不能用中心偏向代替整体分离、正对或明确距离。relations每项通过subjects引用两个对象，不写requirement_id。')
for kind,tools in PAIR_TOOLS.items():
    RELATION_TOOLS[kind]={'subject_order':'symmetric' if kind in ('externally_tangent','internally_tangent','endpoint_connected') else 'subject,reference',
                          'subject_tools':tools,'executor':'cad_relation_acceptance.measure_pair_relation'}
for kind in ('inside','externally_tangent','interiors_disjoint'):
    RELATION_TOOLS[kind]['subject_tools'].append('parallel_strips')
    RELATION_TOOLS[kind]['executor']='cad_relation_acceptance.measure_pair_relation'
RELATION_TOOLS['inside']['meaning']='Every member inside one circle or rectangle. Boundary contact allowed.'
RELATION_TOOLS['internally_tangent']['meaning']='Distinct circle centers at absolute radius difference. Use inside for roles.'
for kind in CENTER_DIRECTIONS:
    RELATION_TOOLS[kind]['meaning']='Strict center ordering only, no bounding box separation or alignment.'
RELATION_TOOLS['externally_tangent']['meaning']='At least one subject must be a circle. Minimum clearance to actual members is zero, no penetration.'
RELATION_TOOLS['interiors_disjoint']['meaning']='All cross-subject pairs have disjoint interiors. Boundary contact allowed.'
INVENTORY_PROPERTIES=['one_to_one_binding','no_missing_objects','no_extra_objects']
NETWORK_INVENTORY=['whole_network_binding','no_missing_objects','no_extra_objects']
FIELDS={tool:spec['fields'] for tool,spec in PRIMITIVE_TOOLS.items()}


def tool_capabilities():
    """Shared description of existing verification tools, not a new executor."""
    return deepcopy({'schema':'cad.verification-tools.v1','scope':'independent_creation_verification',
        'units':'mm','tolerance_mm':ACCEPTANCE_MM,'primitives':PRIMITIVE_TOOLS,
        'relations':RELATION_TOOLS,
        'repetitions':REPETITION_TOOLS,
        'automatic_checks':{
            'inventory':{'verified_properties':INVENTORY_PROPERTIES,
                'whole_drawing_properties':NETWORK_INVENTORY,
                'scope':'candidate.geometries',
                'enumeration':'Every supplied geometry record, including unsupported types, unselected records and annotation-role records; none filtered out.',
                'boundary':'No-extra applies to this candidate geometry snapshot, not UI overlays or entities outside the supplied array. It does not measure text content.',
                'condition':'Bind primitives one-to-one, then check all remaining records as one network when explicitly requested. No unbound obligations or unexplained objects.'},
            'construction_step':{'scope':'completed backend construction, not device drawing',
                'verified_properties':['operation','segment_count','segment_kind','closed','nonzero_segments','collinear_junction_count'],
                'boundary':'Only explicitly compared expectation fields are proved. Nonzero segment checks currently cover all-line composite paths.',
                'condition':'Explicit constructions expectations must be compared against completed facts bound to the same snapshot and object. Existence of a record alone proves no requirement.'}},
        'boundary':'Other construction/edit contracts may support more; this catalog only describes the independent verifier.'})


class SourceFragment(BaseModel):
    model_config=ConfigDict(extra='forbid')
    source_id: str = Field(min_length=1)
    quote: str = Field(min_length=1,description='一个连续、逐字摘录的原文片段；不可拼接分散文字或改写数字单位。')


class SourceReference(BaseModel):
    model_config=ConfigDict(extra='forbid',json_schema_extra={'oneOf':[
        {'required':['source_id','quote'],'properties':{'source_id':{'type':'string'},'quote':{'type':'string'},'source_refs':{'type':'null'}}},
        {'required':['source_refs'],'properties':{'source_refs':{'type':'array','minItems':1},'source_id':{'type':'null'},'quote':{'type':'null'}}},
        {'required':['full_source_id'],'properties':{'full_source_id':{'type':'string'},'source_id':{'type':'null'},'quote':{'type':'null'},'source_refs':{'type':'null'}}}]})
    full_source_id: str | None = Field(default=None,min_length=1,description='引用sources中真实source_id的完整原文；与所有手写引用字段互斥。')
    source_id: str | None = Field(default=None,min_length=1)
    quote: str | None = Field(default=None,min_length=1,description='仅用于一段连续原文；多个分散依据改用source_refs。')
    source_refs: list[SourceFragment] | None = Field(default=None,min_length=1,max_length=12,
        description='分散或跨轮次的依据分别引用，每项给真实source_id和连续原文quote。与顶层source_id/quote二选一。')

    @model_validator(mode='after')
    def one_reference_form(self):
        if self.full_source_id is not None:
            if any(v is not None for v in (self.source_id,self.quote,self.source_refs)):
                raise ValueError('full_source_id cannot overwrite a supplied quote or source_refs')
            return self
        if self.source_refs is not None:
            if self.source_id is not None or self.quote is not None:
                raise ValueError('use source_refs OR source_id/quote, never both')
        elif self.source_id is None or self.quote is None:
            raise ValueError('source_id/quote or source_refs is required')
        return self


class Obligation(SourceReference):
    requirement_id: str = Field(min_length=1,description='本验收计划内唯一对象标识；relations.subjects必须逐字使用这里声明的标识，不能另用角色别名。')
    tool: Literal[*PRIMITIVE_TOOLS]
    expected_mm: dict[str,float]
    sweep_degrees: float | None = Field(default=None,gt=0,lt=360,strict=True,
        description='仅原生圆弧，逆时针几何跨度，单位度。独立于 expected_mm，不表示绘制方向。')

    @model_validator(mode='after')
    def arc_only(self):
        if self.sweep_degrees is not None and self.tool!='arc':
            raise ValueError('sweep_requires_native_arc')
        return self


class ConstructionRequirement(SourceReference):
    subject: str
    operation: Literal['add_composite_path']
    segment_count: int = Field(ge=1,le=100)
    segment_kind: Literal['line','bezier','spline','arc'] | None = None
    closed: bool | None = None
    nonzero_segments: bool | None = None
    collinear_junction_count: int | None = Field(default=None,ge=0,le=100)


PositiveMeasure=Annotated[float,Field(gt=0,allow_inf_nan=False)]


class RepetitionRequirement(SourceReference):
    requirement_id: str = Field(min_length=1)
    scope: Literal['whole_drawing','remaining_geometry','logical_group'] = 'whole_drawing'


class RadialBranches(RepetitionRequirement):
    family: Literal['radial_branches']
    main_count: int = Field(ge=2,le=50)
    sides_per_main: int = Field(ge=1,le=8)
    maximum_radius_mm: PositiveMeasure | None = None
    side_length_mm: PositiveMeasure | None = None
    anchor_radius_mm: PositiveMeasure | None = None
    branch_angle_degrees: float | None = Field(default=None,gt=0,lt=180)

    @model_validator(mode='after')
    def branch_budget(self):
        if self.main_count*(1+self.sides_per_main)>100:
            raise ValueError('branch_network_exceeds_existing_entity_budget')
        return self


class ParallelStrips(RepetitionRequirement):
    family: Literal['parallel_strips']
    count: int = Field(ge=2)
    length_mm: PositiveMeasure
    width_mm: PositiveMeasure
    spacing_mm: float = Field(ge=0,allow_inf_nan=False)
    spacing_reference: Literal['edge','center']


class Stairs(RepetitionRequirement):
    family: Literal['stairs']
    count: int = Field(ge=1)
    step_width_mm: PositiveMeasure
    step_height_mm: PositiveMeasure


class HexagonalTiling(RepetitionRequirement):
    family: Literal['hexagonal_tiling']
    columns: int = Field(ge=1)
    rows: int = Field(ge=1)
    side_length_mm: PositiveMeasure


class ToothBoundary(RepetitionRequirement):
    family: Literal['tooth_boundary']
    count: int = Field(ge=3,le=100)
    outer_radius_mm: PositiveMeasure
    root_radius_mm: PositiveMeasure | None = None
    tip_angle_degrees: float | None = Field(default=None,gt=0,lt=180)


class IsometricEdges(RepetitionRequirement):
    family: Literal['isometric_cube_edges']
    projected_edge_length_mm: PositiveMeasure | None = None


Coordinate=Annotated[float,Field(allow_inf_nan=False)]


class StrokeChain(RepetitionRequirement):
    family: Literal['stroke_chain_crossbar']
    chain_points_mm: list[tuple[Coordinate,Coordinate]] = Field(min_length=3,max_length=3)
    crossbar_y_mm: Coordinate


def _repetition_tool(model,properties,boundary,executor='cad_repetition_acceptance.measure_repetition_contracts'):
    fields={k:v for k,v in model.model_fields.items()
            if k not in RepetitionRequirement.model_fields and k!='family'}
    return {'executor':executor,
            'scope':'whole_drawing alone, remaining_geometry with primitives, logical_group for multiple independently measured groups',
            'required_fields':[k for k,v in fields.items() if v.is_required()],
            'optional_fields':[k for k,v in fields.items() if not v.is_required()],
            'verified_properties':properties,'boundary':boundary}


REPETITION_TOOLS={
    'isometric_cube_edges':_repetition_tool(IsometricEdges,['twelve_edges','isometric_axes','equal_projected_lengths','cube_incidence'],
        'Complete projected cube wireframe only. No line style or hidden-edge styling.',
        'cad_projection_acceptance.measure_isometric_edges'),
    'stroke_chain_crossbar':_repetition_tool(StrokeChain,['open_straight_linework','crossbar_intersections'],
        'Three ordered chain points and a horizontal crossbar. No stroke width, drawing sequence or record count.',
        'cad_stroke_acceptance.measure_stroke_contract'),
    'radial_branches':{**_repetition_tool(RadialBranches,
        ['straight_line_network','common_center','rotation_and_attachment_verified'],
        'No color, fixed center, area or drawing order guarantee. Rotation step is 360/main_count degrees.'),
        'conditional_properties':{'paired_side_mirror_symmetry':'sides_per_main == 2'}},
    'parallel_strips':_repetition_tool(ParallelStrips,['horizontal_aligned_rectangles'],
        'Horizontal closed strips only. edge means clear gap, center means center spacing.'),
    'stairs':_repetition_tool(Stairs,['simple_straight_path','alternating_steps'],
        'Local run and rise only. Does not specify traversal direction, absolute position or closure.'),
    'hexagonal_tiling':_repetition_tool(HexagonalTiling,['regular_hexagons','edge_connected','staggered_grid'],
        'Closed cells with shared edges. No fixed world orientation.'),
    'tooth_boundary':_repetition_tool(ToothBoundary,['single_closed_boundary','rotational_repetition','nonzero_tip_width'],
        'Approximate outline only, no involute profile guarantee. Use radii, not diameters.')}


class VerificationPlan(BaseModel):
    model_config=ConfigDict(extra='forbid')
    schema_version: Literal['cad.independent-verification.v1']
    obligations: list[Obligation] = Field(max_length=12)
    unsupported_requirements: list[str]
    semantic_coverage: Literal['complete','partial']
    relations: list['Relation'] = Field(default_factory=list,max_length=20)
    constructions: list[ConstructionRequirement] = Field(default_factory=list,max_length=12)
    repetitions: list[Annotated[RadialBranches|ParallelStrips|Stairs|HexagonalTiling|ToothBoundary|IsometricEdges|StrokeChain,
                                Field(discriminator='family')]] = Field(default_factory=list,max_length=12)


class Relation(SourceReference):
    kind: Literal[*RELATION_TOOLS]
    subjects: list[str] = Field(min_length=2,max_length=2,description='按顺序引用两个不同的义务ID。结构组按关系目录引用repetitions.requirement_id，不能使用生成计划ID或未声明别名。')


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


SOURCE_REVISION_GUIDANCE=(
    '按sources的轮次顺序核对用户要求。同一对象同一属性被明确更正时，以最后一次有效更正为准，'
    '即使恢复到早先数值也引用最新一轮。保留未更正的条件，不把不同对象或不同属性互相覆盖。')


def planning_messages(ledger):
    sources=[{'source_id':s['source_id'],'text':s['text']} for s in ledger['sources']]
    return [{'role':'system','content':
        '你是独立CAD验收Agent。仅依据用户原文和有效历史要求规划检查，不查看生成计划或候选数值。'
        '仅生成预览、不执行设备是交付范围，保留在原文中由覆盖审查核对candidate_scope，不需要为此虚构图元。'
        '要求实际操作设备、验证设备状态或确认客户端显示结果则不能用候选构造证明。'
        '为每个独立对象建立验收义务，引用真实source_id及原文quote。使用毫米填写expected_mm，坐标单位按用户要求换算。'
        '来源引用二选一：一段连续原文用source_id/quote；多个分散依据用source_refs数组，每段单列source_id和逐字quote。'
        '优先用full_source_id引用sources内一个真实编号的完整原文，省略source_id/quote/source_refs，避免手写原文改写。编号只证明来源绑定，不证明语义覆盖。'
        '共同位置、局部尺寸或跨轮补参不相邻时分别引用，禁止把它们拼接成一个quote。可直接引用包含中间文字的完整连续长句。'
        '圆用circle；轴平行矩形用rectangle（原文指定中心时推算左下角）；线段用line。'
        '原生圆弧arc可验半径、圆心、原生起止点。明确要求扫角时在expected_mm同级填写sweep_degrees，'
        '从原生起点逆时针至终点的正角度，跨零按360取模。顺时针路径须交换原生端点，实际遍历方向仍须另证。astroid为四尖点星形线，'
        'cardioid仅为数学心形线，不代表普通爱心。两种拟合工具限整图一条闭合折线，不能证明朝向。'
        'expected_mm必须含工具required_fields；位置字段仅在原文明确要求时填写，不能为未指定位置编造0坐标。'
        '多对象逐一绑定：每个圆的明确圆心center_x、center_y与对应半径必须在同一条义务内；矩形位置和宽高同理。不能只核对尺寸集合。'
        '未指定位置和朝向不是用户缺失要求；实际工具的轴平行保证也不是用户额外要求。原文明确的位置等字段不得省略。'
        '后端会将义务一一绑定到不同真实图元，并拒绝遗漏或多余图元，因此对象数量与无额外辅助图元无需另造工具。'
        '每个独立结构在repetitions中列一个合同，依据measurement_tools.repetitions选择family，仅按原文填写期望。'
        'isometric_cube_edges限完整十二棱等轴投影，stroke_chain_crossbar用三个顺序端点与横笔高度。'
        'parallel_strips区分净距edge与中心距center，stairs填写每级宽高，hexagonal_tiling填写列行及边长，'
        'tooth_boundary仅验近似轮廓，直径须换算为半径。不可凭空指定间距基准、方向或未要求的尺寸。'
        '径向网络用radial_branches，按原文填写main_count、sides_per_main；'
        '明确要求最大半径才填写maximum_radius_mm。后端复用已有分支测量器检查旋转对应、共同中心与侧枝连接。'
        '该测量器也核验全部为直线；每主枝恰有两侧枝时核验每对侧枝关于主枝镜面对称。旋转对应的步长为360/main_count度。'
        '单独结构用scope=whole_drawing。一个结构外还有独立图元时用scope=remaining_geometry，'
        '多个结构全部用scope=logical_group，每组独立引用原文，由后端按真实装配或对象成员并逐组实测绑定，不填写执行器ID。'
        'obligations仅列结构外的独立图元。结构成员不能再逐个列作独立图元。'
        '上下左右关系可引用整个结构的repetitions.requirement_id，按全部成员的包围盒比较，direct_还要求垂直于该方向的中心坐标一致。'
        '同尺寸组按原文明确的关系区分，不能凭名称猜成员。parallel_strips可整体在一个圆或矩形内、与圆外切或与其他条带组、矩形、圆内部不交。'
        '按实际成员核验，组和圆外切只要求至少一条接触且全部不侵入，不证明每条都相切。constructions只能引用独立图元。'
        '未指定的中心、侧枝端点无需编造。额外颜色、固定位置、面积、顺序等要求没有该工具保证，必须保留未知。'
        '用户明确要求复合路径构造过程时，在constructions填写独立期望：subject引用对象requirement_id、operation、segment_count，'
        '全部同类型段时填写segment_kind，要求闭合时填写closed；各项依据原文而非实际候选值。'
        '明确要求每段非零长度且全部为直线时，填写nonzero_segments=true，后端使用既有端点导数逐段核验。'
        '闭合直线复合路径的共线连接点数量用collinear_junction_count，后端复用既有折线拐角测量；它不是最终轮廓的边数。'
        '后端将逐项比较成功执行记录，不能仅凭存在执行记录就宣称数量匹配。不支持的构造过程仍列未知；这不是obligation.tool。'
        'rectangle同时核验轴平行、有效闭合；circle核验原生闭合圆；这些是单对象属性，不代替对象间关系。'
        'rectangle还证明合并共线采样点后有四条直边、四个直角；这不证明原始控制段记录数或使用了哪一种构造算法。'
        'relations引用两个对象的requirement_id：inside内对象在前、外对象在后；concentric中心相同；'
        'independent_closed表示不同CAD对象各自闭合，允许接触；separate_closed更强，表示闭合轮廓拓扑分离；'
        'interiors_disjoint只要求内部不重叠，可边界接触。不要将独立对象自动解释成互不接触。'
        'externally_tangent核对圆与另一圆、矩形或条带组外切，endpoint_connected核对端点或矩形角点重合。方向关系先目标后参照，'
        +RELATION_GUIDANCE+
        'creation_before表示后端成功创建图元的先后顺序，前对象在前、后对象在后；来源要求先后时必须检查。'
        '它不证明设备喷绘／走线顺序，设备顺序要求仍须保留未知。内外嵌套、共同中心及对象关系须显式列出。'
        '不能把不支持的要求偷偷省略。其他关系、曲线、非轴平行矩形、多步编辑等本轮工具不能完整检验的要求'
        '列入unsupported_requirements并标记partial。归属不明或冲突未解决时保留未知。'
        +SOURCE_REVISION_GUIDANCE+
        'semantic_coverage是你的解释声明，不是数学证明。不要输出通过结论或实际测量值，只输出符合schema的JSON。'},
        {'role':'user','content':json.dumps({'sources':sources,'measurement_tools':tool_capabilities(),
            'output_schema':VerificationPlan.model_json_schema()},ensure_ascii=False)}]


def _expand_source(item,ledger):
    if not item.get('full_source_id'):return item
    item=dict(item)
    ref=item.pop('full_source_id')
    item.update(source_id=ref,quote=next((s['text'] for s in ledger['sources'] if s['source_id']==ref),''))
    return item


def _source_evidence(item,ledger):
    from .cad_requirement_ledger import bind_source_fragments
    item=_expand_source(item,ledger)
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
    for section in ('obligations','relations','constructions','repetitions'):
        plan[section]=[_expand_source(item,ledger) for item in plan[section]]
    if len(plan['repetitions'])>1:
        if any(r['scope']!='logical_group' for r in plan['repetitions']):
            raise ValueError('multiple_structures_require_logical_groups')
    elif plan['repetitions']:
        mixed=plan['repetitions'][0]['scope']=='remaining_geometry'
        if mixed!=bool(plan['obligations']) or plan['repetitions'][0]['scope']=='logical_group':
            raise ValueError('repetition_scope_requires_matching_primitive_inventory')
    ids=[o['requirement_id'] for o in plan['obligations']+plan['repetitions']]
    if len(ids)>1 and any(o['tool'] in {'astroid','cardioid'} for o in plan['obligations']):
        raise ValueError('curve_fit_requires_single_object')
    if len(ids)!=len(set(ids)):
        raise PlanReferenceError('duplicate_requirement_id',{'declared_requirement_ids':ids,
            'duplicate_ids':sorted({v for v in ids if ids.count(v)>1})})
    source_errors=[];first_error=None
    for section in ('obligations','relations','constructions','repetitions'):
        for index,item in enumerate(plan[section]):
            try:
                evidence=_source_evidence(item,ledger)
                if section=='obligations':item['source_evidence']=evidence
            except SourceEvidenceError as exc:
                if first_error is None:first_error=exc
                source_errors.append({'path':f'{section}.{index}',**deepcopy(exc.diagnostic)})
    if first_error is not None:
        first_error.diagnostic['invalid_sources']=source_errors
        raise first_error
    import math
    for o in plan['obligations']:
        fields=set(o['expected_mm']);tool=o['tool']
        if not set(PRIMITIVE_TOOLS[tool]['required_fields'])<=fields<=set(FIELDS[tool]):
            raise ValueError('incomplete_or_unknown_measurement_parameters')
        if any(not math.isfinite(v) for v in o['expected_mm'].values()):raise ValueError('nonfinite_expectation')
        if any(o['expected_mm'][k]<=0 for k in ['radius','width','height'] if k in o['expected_mm']):raise ValueError('nonpositive_expectation')
    invalid=[]
    object_tools={o['requirement_id']:o['tool'] for o in plan['obligations']}
    for index,construction in enumerate(plan['constructions']):
        if construction['subject'] not in object_tools:
            raise PlanReferenceError('unbound_construction',{'declared_requirement_ids':list(object_tools),
                'invalid_constructions':[{'path':f'constructions[{index}].subject','subject':construction['subject']}]})
    groups={r['requirement_id']:r['family'] for r in plan['repetitions']}
    object_tools.update(groups)
    for index,relation in enumerate(plan['relations']):
        kind=relation['kind']
        supported=RELATION_TOOLS[kind]['subject_tools']
        if set(relation['subjects'])<=object_tools.keys():
            tools=['repetition_measurement' if s in groups and kind in DIRECTIONS else object_tools[s]
                   for s in relation['subjects']]
            if (any(t not in supported for t in tools)
                    or (kind=='externally_tangent' and 'circle' not in tools)
                    or (kind=='inside' and tools[1]=='parallel_strips')):
                raise ValueError('unsupported_primitive_pair_for_relation')
        if (len(set(relation['subjects']))!=2 or not set(relation['subjects'])<=object_tools.keys()):
            invalid.append({'path':f'relations[{index}].subjects','subjects':relation['subjects'],
                'undeclared_ids':sorted(set(relation['subjects'])-object_tools.keys()),
                'distinct_subjects_required':len(set(relation['subjects']))!=2})
    if invalid:
        raise PlanReferenceError('unbound_relation',{'declared_requirement_ids':list(object_tools),'invalid_relations':invalid})
    return plan


def _reference_repair_body(payload):
    """Only identifier spelling may change, never the requested checks."""
    body=VerificationPlan.model_validate(payload).model_dump(mode='json',exclude_none=True)
    for obligation in body['obligations']:obligation.pop('requirement_id')
    for repetition in body['repetitions']:repetition.pop('requirement_id')
    for relation in body['relations']:relation.pop('subjects')
    for construction in body['constructions']:construction.pop('subject')
    return body


def _source_repair_body(payload):
    """A source correction cannot alter objects, checks, values or coverage."""
    body=VerificationPlan.model_validate(payload).model_dump(mode='json',exclude_none=True)
    for section in ('obligations','relations','constructions','repetitions'):
        for item in body[section]:
            for key in ('source_id','quote','source_refs','full_source_id'):item.pop(key,None)
    return body


def _execution_snapshot_matches(evidence,geometry_hash):
    return (evidence.get('authority')=='deterministic_construction_executor'
        and evidence.get('scope')=='backend_creation_order_not_device_drawing'
        and evidence.get('geometry_hash')==geometry_hash)


def _creation_order(pair,execution_evidence,geometries):
    """Query executor-completed events, never infer order from entity IDs."""
    evidence=execution_evidence or {}
    if not _execution_snapshot_matches(evidence,geometry_evidence_hash(geometries)):
        return None,{'reason':'missing_or_stale_execution_evidence'}
    ordinals=[]
    for geometry in pair:
        events=[e for e in evidence.get('completed_steps',[]) if geometry['id'] in e['created_geometry_ids']]
        if len(events)!=1:return None,{'reason':'creation_origin_not_unique'}
        ordinals.append(events[0]['ordinal'])
    if ordinals[0]==ordinals[1]:return None,{'reason':'same_step_no_interobject_order_evidence','creation_ordinals':ordinals}
    return ordinals[0]<ordinals[1],{'creation_ordinals':ordinals,
        'scope':'backend_creation_order_not_device_drawing'}


def _construction_match(requirement,geometry,execution,geometries):
    if geometry is None or not _execution_snapshot_matches(execution or {},geometry_evidence_hash(geometries)):
        return None,{'reason':'missing_or_stale_execution_evidence'}
    steps=[s for s in execution.get('completed_steps',[]) if geometry['id'] in s.get('created_geometry_ids',[])]
    if len(steps)!=1:return None,{'reason':'creation_origin_not_unique'}
    step=steps[0];actual={'operation':step['op'],**(step.get('construction_facts') or {})}
    expected={k:requirement[k] for k in ('operation','segment_count','segment_kind','closed','nonzero_segments','collinear_junction_count') if k in requirement}
    if any(k not in actual for k in expected if k!='segment_kind') or ('segment_kind' in expected and 'segment_kinds' not in actual):
        return None,{'reason':'missing_completed_step_facts','expected':expected,'actual':actual}
    passed=all(actual[k]==v for k,v in expected.items() if k!='segment_kind')
    if 'segment_kind' in expected:
        passed=passed and len(actual['segment_kinds'])==actual.get('segment_count') and all(k==expected['segment_kind'] for k in actual['segment_kinds'])
    return passed,{'expected':expected,'actual':actual,'scope':'completed_backend_construction_not_device_drawing'}


def _measure_whole_drawing(family,contract,geometries):
    if family=='isometric_cube_edges':
        from .cad_projection_acceptance import measure_isometric_edges
        proof=measure_isometric_edges(geometries,contract.get('projected_edge_length_mm'))
    elif family=='stroke_chain_crossbar':
        from .cad_stroke_acceptance import crossbar_intersections,measure_stroke_contract
        points=contract['chain_points_mm']
        crossbar=crossbar_intersections(points,contract['crossbar_y_mm'])
        if not crossbar:raise ValueError('invalid_crossbar_intersections')
        proof=measure_stroke_contract(dict(chain_points_mm=points,crossbar_endpoints_mm=crossbar),geometries)
    else:
        from .cad_repetition_acceptance import measure_repetition_contracts
        proof=measure_repetition_contracts({family:contract},geometries)
        return proof['measured_contracts'][family],proof['checks'],proof['geometry_ids']
    return proof,proof['checks'],proof['checks'][0]['geometry_ids']


def _curve_query(tool,g):
    from .cad_curve_fit_acceptance import verify_astroid,verify_cardioid
    fit=verify_astroid(g) if tool=='astroid' else verify_cardioid(g)
    if not fit['passed']:
        return {'tool':'unsupported','geometry_ids':[g['id']],'values':{},'fit':fit}
    if tool=='astroid':
        values=[*fit['center_mm'],fit['radius_mm']]
    else:
        x,y,X,Y=fit['bounds_mm']
        values=[X-x,Y-y,*fit['cusp_mm']]
    return {'tool':tool,'geometry_ids':[g['id']],'values':dict(zip(FIELDS[tool],values)),'fit':fit}


def _check_group(requirement,group,ledger):
    family=requirement['family']
    tool=REPETITION_TOOLS[family]
    expected={k:requirement[k] for k in tool['required_fields']+tool['optional_fields'] if k in requirement}
    contract=dict(expected)
    if family=='radial_branches':
        contract['entity_count']=expected['main_count']*(1+expected['sides_per_main'])
    if family=='tooth_boundary':
        contract.setdefault('root_radius_mm',None)
        contract.setdefault('tip_angle_degrees',None)
    valid=None;details={};ids=[]
    try:
        if not group:raise ValueError('missing_repetition_members')
        spec,kernel_checks,ids=_measure_whole_drawing(family,contract,group)
        if spec and kernel_checks:
            valid=(all(c.get('status')=='passed' for c in kernel_checks)
                   and ids==[g['id'] for g in group] and len(set(ids))==len(ids))
            details={'expected':expected,'observed':spec,'kernel_checks':kernel_checks,
                     'family':family,'verified_properties':[]}
            if valid:
                properties=list(tool['verified_properties'])
                if family=='radial_branches':
                    details['rotation_step_degrees']=360/spec['main_count']
                    if spec['sides_per_main']==2:properties.append('paired_side_mirror_symmetry')
                details['verified_properties']=properties
    except (ValueError,KeyError,TypeError,ArithmeticError) as exc:
        valid=False;details={'family':family,'expected':expected,'error':str(exc)}
    return {'tool':'repetition_measurement','requirement_id':requirement['requirement_id'],'scope':requirement['scope'],
        **_source_identity(requirement),'source_evidence':_source_evidence(requirement,ledger),
        'geometry_ids':ids,'measurements':details,'status':'passed' if valid else 'unverified' if valid is None else 'failed',
        'authority':'backend_measured_geometry'}


class AmbiguousMembership(ValueError):
    """A missing source relation may resolve the binding during coverage review."""


def _measured_groups(requirements,geometries,used,execution,ledger):
    """Use logical identity only for membership. Each match needs measured proof."""
    remaining=[g for i,g in enumerate(geometries) if i not in used]
    if len(requirements)==1:
        return [(None,remaining)],[[_check_group(requirements[0],remaining,ledger)]]
    if not _execution_snapshot_matches(execution or {},geometry_evidence_hash(geometries)):
        raise ValueError('missing_or_stale_execution_evidence')
    memberships=execution.get('geometry_memberships') or {}
    if Counter(gid for ids in memberships.values() for gid in ids)!=Counter(g['id'] for g in geometries):
        raise ValueError('incomplete_or_overlapping_memberships')
    available={g['id']:g for g in remaining}
    groups=[]
    for key,ids in memberships.items():
        members=[available[i] for i in ids if i in available]
        if not members:continue
        if len(members)!=len(ids):raise ValueError('split_logical_group')
        groups.append((key,members))
    if len(groups)!=len(requirements):raise ValueError('logical_group_count_mismatch')
    return groups,[[_check_group(r,members,ledger) for _,members in groups] for r in requirements]


def _bind_groups(requirements,geometries,used,execution,ledger,relations,bound):
    from scipy.optimize import linear_sum_assignment
    import numpy as np
    groups,matrix=_measured_groups(requirements,geometries,used,execution,ledger)
    if len(requirements)==1:return matrix[0]
    domains={r['requirement_id']:{j for j,c in enumerate(row) if c['status']=='passed'}
             for r,row in zip(requirements,matrix)}
    objects=[members for _,members in groups]
    for key,g in bound.items():
        domains[key]={len(objects)}
        objects.append(g)
    _relation_candidates(relations,domains,objects)
    blocked=np.array([[j not in domains[r['requirement_id']] for j in range(len(groups))]
                      for r in requirements])
    rows,cols=linear_sum_assignment(blocked)
    if blocked[rows,cols].any():raise ValueError('no_complete_measured_group_binding')
    # A second complete assignment must omit at least one chosen pair.
    for row,col in zip(rows,cols):
        blocked[row,col]=True
        if not blocked[linear_sum_assignment(blocked)].any():
            raise AmbiguousMembership('ambiguous_measured_group_binding')
        blocked[row,col]=False
    return [{**matrix[i][j],'logical_group_id':groups[j][0]} for i,j in zip(rows,cols)]


def _pair_check(kind,pair,execution,geometries):
    """The candidate search and final evidence must use identical predicates."""
    from .cad_relation_acceptance import _region,measure_pair_relation
    if kind=='creation_before':
        return _creation_order(pair,execution,geometries)
    if kind=='separate_closed':
        from .agent_skills import analyze_geometry_topology
        details=analyze_geometry_topology(pair,tolerance_mm=ACCEPTANCE_MM)
        return (details.get('ok') is True and details.get('closed_loop_count')==2
                and details.get('disconnected_component_count')==2),details
    if kind=='independent_closed':
        count=sum(_region(g) is not None for g in pair)
        distinct=pair[0]['id']!=pair[1]['id']
        return distinct and count==2,{'distinct_geometry_ids':distinct,
            'closed_primitive_count':count,'contact_allowed':True}
    return measure_pair_relation(kind,*pair)


def _relation_candidates(relations,domains,geometries,*,execution=None,primitive=False):
    """Keep measured pair compatibility as well as each role's projected domain."""
    pairs=[]
    for relation in relations:
        a,b=relation['subjects']
        kind=relation['kind']
        if not primitive and kind not in PAIR_TOOLS and kind not in {'inside','interiors_disjoint','concentric'}:continue
        left,right=domains.get(a,set()),domains.get(b,set())
        if not left or not right or len(left)==len(right)==1:continue
        valid={(i,j) for i in left for j in right if i!=j and
               _pair_check(kind,[geometries[i],geometries[j]],execution,geometries)[0] is True}
        pairs.append((a,b,valid))
    # Propagate across connected requirements without enumerating permutations.
    changed=True
    while changed:
        changed=False
        for a,b,pairs_ab in pairs:
            valid=[(i,j) for i,j in pairs_ab if i in domains[a] and j in domains[b]]
            if not valid:continue  # keep witnesses for the failed final check
            for key,remaining in ((a,{i for i,_ in valid}),(b,{j for _,j in valid})):
                if len(remaining)<len(domains[key]):
                    domains[key]=remaining
                    changed=True
    # A fixed traversal order keeps the work limit independent of relation order.
    return sorted(pairs,key=lambda p:(len(p[2]),p[0],p[1],sorted(p[2])))


# Limit alternative assignments, never the number of checks on a chosen witness.
MAX_BINDING_NODES=4096


def _joint_assignment(domains,pairs,matrices,geometries):
    """Find an injective witness. Branch only on a violated pair, never on unrelated roles."""
    import numpy as np
    from scipy.optimize import linear_sum_assignment
    roles=sorted(domains)
    indices=sorted(set().union(*domains.values()),key=lambda i:str(geometries[i]['id']))
    rows={key:i for i,key in enumerate(roles)}
    cols={index:j for j,index in enumerate(indices)}
    costs=np.full((len(roles),len(indices)),np.inf)
    for _,obligations,actual,cost,_ in matrices:
        for row,obligation in enumerate(obligations):
            key=obligation['requirement_id']
            for col,(index,_) in enumerate(actual):
                if index in domains[key]:costs[rows[key],cols[index]]=cost[row,col]
    visited=0
    def search(matrix):
        nonlocal visited
        if visited>=MAX_BINDING_NODES:
            raise ValueError('joint_binding_budget_exhausted')
        visited+=1
        try:
            rr,cc=linear_sum_assignment(matrix)
        except ValueError:  # no complete assignment under the current exclusions
            return None
        if len(rr)!=len(roles):return None
        witness={roles[r]:indices[c] for r,c in zip(rr,cc)}
        for a,b,allowed in pairs:
            if (witness[a],witness[b]) in allowed:continue
            if not allowed:return None
            # Every valid solution must change at least one of these choices.
            # Partition into a different A, or the same A with a compatible B.
            row=rows[a];col=cols[witness[a]]
            branch=matrix.copy()
            branch[row,col]=np.inf
            result=search(branch)
            if result is not None:return result
            branch=matrix.copy()
            branch[row,:]=np.inf
            branch[row,col]=matrix[row,col]
            for j,index in enumerate(indices):
                if (witness[a],index) not in allowed:branch[rows[b],j]=np.inf
            return search(branch)
        return witness
    return search(costs),visited


def _narrow_mixed_membership(plan,domains,geometries,ledger,execution):
    """Bind independent roles to real groups before choosing among equal primitives."""
    repetitions=plan['repetitions']
    count=len(plan['obligations'])
    if len(domains)!=count:return
    if len(repetitions)>1:
        if not _execution_snapshot_matches(execution or {},geometry_evidence_hash(geometries)):
            raise ValueError('missing_or_stale_execution_evidence')
        # Taking a member of such a group would necessarily split the assembly.
        memberships=execution['geometry_memberships']
        reserved={gid for ids in memberships.values() if len(ids)>count for gid in ids}
        # If every requested structure needs several members and there are
        # exactly that many multi-member assemblies, none can be consumed.
        multi=[ids for ids in memberships.values() if len(ids)>1]
        if len(multi)==len(repetitions) and all(r['family']=='parallel_strips' for r in repetitions):
            reserved.update(i for ids in multi for i in ids)
        for domain in domains.values():
            domain.difference_update(i for i,g in enumerate(geometries) if g['id'] in reserved)
    _relation_candidates(plan['relations'],domains,geometries)
    if len(repetitions)==1 and len(set().union(*domains.values()))>count:
        # A direction against a whole group must also hold for each member.
        # Orthogonal centre alignment is checked only on the final group.
        from .cad_relation_acceptance import measure_pair_relation
        group=repetitions[0]['requirement_id']
        for relation in plan['relations']:
            subjects=relation['subjects']
            if group not in subjects or relation['kind'] not in DIRECTIONS:continue
            key=subjects[1-subjects.index(group)]
            kind=relation['kind'].removeprefix('direct_')
            def supports(i,j):
                a,b=(i,j) if subjects[0]==key else (j,i)
                return measure_pair_relation(kind,geometries[a],geometries[b])[0] is True
            candidates={i for i in domains[key] if
                        sum(supports(i,j) for j in range(len(geometries)) if i!=j)>=len(geometries)-count}
            if candidates:domains[key]=candidates
    used=set().union(*domains.values())
    if len(used)==count and any(len(d)>1 for d in domains.values()):
        groups,matrix=_measured_groups(repetitions,geometries,used,execution,ledger)
        joint=dict(domains)
        for requirement,row in zip(repetitions,matrix):
            joint[requirement['requirement_id']]={len(geometries)+i for i,c in enumerate(row) if c['status']=='passed'}
        _relation_candidates(plan['relations'],joint,[*geometries,*(members for _,members in groups)])
        domains.update({key:joint[key] for key in domains})
        return
    if len(repetitions)!=1:return
    unresolved=[key for key,domain in domains.items() if len(domain)!=1]
    if len(unresolved)!=1:return
    key=unresolved[0]
    group=repetitions[0]['requirement_id']
    relations=[r for r in plan['relations'] if set(r['subjects'])=={key,group}]
    if not relations:return
    from .cad_relation_acceptance import measure_pair_relation
    fixed={next(iter(d)) for k,d in domains.items() if k!=key}
    matches=set()
    for index in domains[key]-fixed:
        remaining=[g for i,g in enumerate(geometries) if i!=index and i not in fixed]
        pair={key:geometries[index],group:remaining}
        if remaining and all(measure_pair_relation(r['kind'],*(pair[s] for s in r['subjects']))[0] is True
                             for r in relations) and _check_group(repetitions[0],remaining,ledger)['status']=='passed':
            matches.add(index)
    if matches:domains[key]=matches


def measure(plan,geometries,ledger,*,execution_evidence=None):
    """Query actual objects, measure with existing tools, bind one-to-one."""
    from scipy.optimize import linear_sum_assignment
    import numpy as np
    measured=[]
    requested={o['tool'] for o in plan['obligations']}
    for g in geometries:
        if len(geometries)==1 and g.get('type')=='polyline' and requested & {'astroid','cardioid'}:
            measured.append(_curve_query(plan['obligations'][0]['tool'],g))
            continue
        if g.get('type')=='arc' and 'arc' in requested:
            from .cad_geometry_measurements import arc_facts
            f=arc_facts(g)
            if not f['radius_mm']>0 or not 0<f['sweep_degrees']<360:
                raise ValueError('invalid_or_full_circle_arc')
            tool='arc';values=dict(zip(FIELDS[tool],[*f['center_mm'],f['radius_mm'],*f['endpoints_mm'][0],*f['endpoints_mm'][1]]))
        elif g.get('type')=='circle':
            f=circle_facts(g);tool='circle';values=dict(zip(FIELDS[tool],[*f['center_mm'],f['radius_mm']]))
        elif (frame:=rectangle_frame(g)) is not None:
            tool='rectangle';values=dict(zip(FIELDS[tool],frame))
        elif g.get('type')=='line':
            # Resolve the delivered direction using the existing path query.
            f=ordered_straight_path([g],[g['start']['x'],g['start']['y']])
            tool='line';values=dict(zip(FIELDS[tool],[*f['points_mm'][0],*f['points_mm'][-1]]))
        else:
            measured.append({'geometry_ids':[g['id']],'tool':'unsupported','values':{}});continue
        measured.append({'geometry_ids':[g['id']],'tool':tool,'values':values,
                         **({'sweep_degrees':f['sweep_degrees']} if tool=='arc' else {})})
    checks=[];unbound=[];used=set();bound={}
    mixed=bool(plan.get('repetitions') and plan['obligations'])
    if len({g['id'] for g in geometries})!=len(geometries):
        raise ValueError('duplicate_geometry_identity')
    matrices=[];domains={}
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
            return max(errors,default=0.0)
        cost=np.array([[discrepancy(o,m) for _,m in actual] for o in obligations])
        # Prefer a complete feasible binding over a lower total error that
        # leaves one object outside tolerance.
        feasible=cost<=ACCEPTANCE_MM
        if tool=='arc':
            for row,o in enumerate(obligations):
                if 'sweep_degrees' in o:
                    feasible[row] &= [abs(m['sweep_degrees']-o['sweep_degrees'])<=ARC_ANGLE_TOLERANCE_DEG
                                      for _,m in actual]
        matrices.append((tool,obligations,actual,cost,feasible))
        for row,o in enumerate(obligations):
            domains[o['requirement_id']]={actual[c][0] for c in np.flatnonzero(feasible[row])}
    binding=witness=None
    if mixed:
        _narrow_mixed_membership(plan,domains,geometries,ledger,execution_evidence)
    if (len(domains)==len(plan['obligations'])==len(set().union(*domains.values()))
            and any(len(d)>1 for d in domains.values())):
        for requirement in plan.get('constructions',[]):
            key=requirement['subject']
            if len(domains.get(key,()))>1:
                matches={i for i in domains[key] if _construction_match(
                    requirement,geometries[i],execution_evidence,geometries)[0] is True}
                if matches:domains[key]=matches
        pairs=_relation_candidates(plan.get('relations',[]),domains,geometries,
                                   execution=execution_evidence,primitive=True)
        if pairs:
            witness,visited=_joint_assignment(domains,pairs,matrices,geometries)
            binding={'status':'matched' if witness else 'no_verified_assignment','nodes':visited}
    for tool,obligations,actual,cost,feasible in matrices:
        allowed=np.array([[i in domains[o['requirement_id']] for i,_ in actual] for o in obligations])
        if witness:
            columns={index:c for c,(index,_) in enumerate(actual)}
            rows=np.arange(len(obligations))
            cols=np.array([columns[witness[o['requirement_id']]] for o in obligations])
        else:
            # Preserve per-tool diagnostic witnesses when no joint match exists.
            rows,cols=linear_sum_assignment(np.where(allowed,cost,(len(obligations)+1)*ACCEPTANCE_MM))
            if not allowed[rows,cols].all():
                rows,cols=linear_sum_assignment(np.where(feasible,cost,(len(obligations)+1)*ACCEPTANCE_MM))
        assigned=set()
        if mixed and len(cols)==len(obligations) and feasible[rows,cols].all():
            # Any feasible unused column could replace its matching row,
            # changing the network membership without changing the contract.
            unused=set(range(len(actual)))-set(cols)
            if not allowed[rows,cols].all():
                raise ValueError('no_complete_measured_group_binding')
            if unused and allowed[:,list(unused)].any():
                raise AmbiguousMembership('ambiguous_repetition_membership')
        for r,c in zip(rows,cols):
            o=obligations[r];index,m=actual[c];used.add(index);assigned.add(r)
            bound[o['requirement_id']]=geometries[index]
            checks.append({'requirement_id':o['requirement_id'],**_source_identity(o),
                'source_evidence':o['source_evidence'],'geometry_ids':m['geometry_ids'],
                'tool':tool,'expected_mm':o['expected_mm'],'actual_mm':m['values'],
                **({'expected_sweep_degrees':o['sweep_degrees'],'actual_sweep_degrees':m['sweep_degrees'],
                    'angle_tolerance_degrees':ARC_ANGLE_TOLERANCE_DEG} if 'sweep_degrees' in o else {}),
                **({'fit':m['fit']} if 'fit' in m else {}),
                'maximum_error_mm':float(cost[r,c]) if o['expected_mm'] else None,'tolerance_mm':ACCEPTANCE_MM,
                'status':'passed' if feasible[r,c] else 'failed','authority':'backend_measured_geometry'})
        unbound.extend(o['requirement_id'] for i,o in enumerate(obligations) if i not in assigned)
    if plan.get('repetitions'):
        by_id={g['id']:i for i,g in enumerate(geometries)}
        for check in _bind_groups(plan['repetitions'],geometries,used,execution_evidence,ledger,plan['relations'],bound):
            checks.append(check)
            if check['status']=='passed':
                bound[check['requirement_id']]=[geometries[by_id[gid]] for gid in check['geometry_ids']]
                for gid in check['geometry_ids']:
                    i=by_id[gid]
                    used.add(i)
                    if measured[i]['tool']=='unsupported':measured[i]['tool']=check['measurements']['family']
    unexplained=[m['geometry_ids'] for i,m in enumerate(measured) if i not in used]
    for relation in plan.get('relations',[]):
        pair=[bound.get(s) for s in relation['subjects']];valid=False;details={}
        if all(pair):
            valid,details=_pair_check(relation['kind'],pair,execution_evidence,geometries)
        checks.append({'tool':relation['kind'],**_source_identity(relation),
            **({'quote':relation['quote']} if relation.get('quote') else {'source_refs':deepcopy(relation['source_refs'])}),
            'source_evidence':_source_evidence(relation,ledger),
            'subjects':relation['subjects'],'geometry_ids':[m['id'] for g in pair if g for m in (g if isinstance(g,list) else [g])],
            'status':'passed' if valid else 'unverified' if valid is None else 'failed',
            'measurements':details,'authority':'backend_measured_geometry'})
    for construction in plan.get('constructions',[]):
        geometry=bound.get(construction['subject'])
        valid,details=_construction_match(construction,geometry,execution_evidence,geometries)
        checks.append({'tool':'construction_step',**_source_identity(construction),
            'source_evidence':_source_evidence(construction,ledger),'subjects':[construction['subject']],
            'geometry_ids':[geometry['id']] if geometry else [],'measurements':details,
            'status':'passed' if valid else 'unverified' if valid is None else 'failed',
            'authority':'backend_measured_execution'})
    satisfied=bool(checks and all(c['status']=='passed' for c in checks) and not unbound and not unexplained
                   and not plan['unsupported_requirements'] and plan['semantic_coverage']=='complete')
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
        **({'joint_binding':binding} if binding else {}),
        **({'execution_evidence':deepcopy(execution_evidence)} if execution_evidence is not None else {})}


def _review_conflicting_tools(plan,ledger,model):
    """Disambiguate overlapping relation tools from source alone, before seeing a candidate."""
    circles={o['requirement_id'] for o in plan['obligations'] if o['tool']=='circle'}
    pairs={}
    for r in plan['relations']:
        pairs.setdefault(frozenset(r['subjects']),set()).add(r['kind'])
    options={}
    for i,r in enumerate(plan['relations']):
        pair=frozenset(r['subjects'])
        kind=r['kind']
        if not pair<=circles:continue
        if kind=='externally_tangent' and 'inside' in pairs[pair]:
            options[i]=['externally_tangent','internally_tangent']
        direction=kind.removeprefix('center_')
        if 'center_'+direction in CENTER_DIRECTIONS and pairs[pair]&{'externally_tangent','internally_tangent'}:
            options[i]=[direction,'center_'+direction]
    if not options:return plan,None
    review={'relation_indices':list(options),'status':'unresolved','original_plan':deepcopy(plan)}
    try:
        reply=model([{'role':'system','content':RELATION_GUIDANCE+
            '独立核对同一对对象的组合关系。区分相切解的方位与轮廓整体分离，区分内部接触与外部接触。'
            '必须忠实于原文，不得削弱明确的整体分离要求。原文有歧义或矛盾时返回空列表。'
            '只输出JSON {"decisions":[{"index":整数下标,"kind":"所选工具","reason":"原文依据"}]}，'
            '按options给定的零起始关系下标顺序逐项回答，每项仅从对应工具中选择。'},
            {'role':'user','content':json.dumps({'sources':ledger['sources'],'plan':plan,
                'options':options},ensure_ascii=False)}])
        review['response']=deepcopy(reply)
        decisions=reply.get('decisions') if isinstance(reply,dict) else None
        if not isinstance(decisions,list) or len(decisions)!=len(options):return plan,review
        revised=deepcopy(plan)
        for i,d in zip(options,decisions):
            if (not isinstance(d,dict) or d.get('index')!=i or d.get('kind') not in options[i]
                    or not isinstance(d.get('reason'),str) or not d['reason'].strip()):return plan,review
            revised['relations'][i]['kind']=d['kind']
            if d['kind']=='externally_tangent' and 'inside' in pairs[frozenset(revised['relations'][i]['subjects'])]:
                return plan,review
        if revised==plan:
            review['status']='confirmed'
            return plan,review
        for o in revised['obligations']:o.pop('source_evidence',None)
        revised=parse_plan(revised,ledger)
        review['status']='revalidated'
        return revised,review
    except (ValueError,TypeError,KeyError,RuntimeError) as exc:
        review['error']=str(exc)
        return plan,review


def run(ledger,geometries,model,*,execution_evidence=None):
    """Plan checks; share one correction slot for source or internal references."""
    correction=None;correction_key='reference_correction'
    stage='verification_plan'
    try:
        messages=planning_messages(ledger)
        payload=model(messages)
        if isinstance(payload,dict) and (payload.get('unsupported_requirements')
                                         or payload.get('semantic_coverage')=='partial'):
            stage='incomplete_verification_plan'
        try:
            plan=parse_plan(payload,ledger)
        except ValidationError as exc:
            errors=exc.errors(include_input=False,include_url=False)
            if not all(e['type']=='extra_forbidden' and len(e['loc'])==3
                       and e['loc'][0]=='relations' and e['loc'][2]=='requirement_id' for e in errors):
                raise
            correction_key='schema_correction'
            correction={'original_plan':deepcopy(payload),'diagnostic':errors,'status':'requested'}
            repaired=model([*messages,{'role':'assistant','content':json.dumps(payload,ensure_ascii=False)},
                {'role':'user','content':json.dumps({'errors':errors,
                    'instruction':'只删除报错关系项中多余的requirement_id字段。保留subjects和其他所有内容，返回完整计划JSON。'},ensure_ascii=False)}])
            correction['corrected_plan']=deepcopy(repaired)
            expected=deepcopy(payload)
            for e in errors:del expected['relations'][e['loc'][1]]['requirement_id']
            if repaired!=expected:raise ValueError('schema_correction_changed_checks')
            plan=parse_plan(repaired,ledger)
            correction['status']='schema_validated'
        except (PlanReferenceError,SourceEvidenceError) as exc:
            source_error=isinstance(exc,SourceEvidenceError)
            diagnostic=exc.diagnostic if source_error else exc.reference_diagnostic
            correction_key='source_correction' if source_error else 'reference_correction'
            correction={'original_plan':deepcopy(payload),'diagnostic':diagnostic,'status':'requested'}
            source_instruction=('请一次修正全部invalid_sources/invalid_fragments。只允许修改source_id、quote、source_refs；'
                '也可删除手写引用并用full_source_id引用original_sources中的完整来源编号，不得同时保留错误引文。'
                '逐字复制sources中的连续原文，不为语法通顺补词，不改写单位或数字，不猜测或拼接原文。'
                '不得改变对象ID、对象数量、顺序、工具、数值、过程期望、关系、未知要求或覆盖声明。')
            repaired=model([*messages,{'role':'assistant','content':json.dumps(payload,ensure_ascii=False)},
                {'role':'user','content':json.dumps({'error':str(exc),('source_diagnostic' if source_error else 'reference_diagnostic'):diagnostic,
                    **({'original_sources':ledger['sources']} if source_error else {}),
                    'instruction':(source_instruction if source_error else '请依据原始要求纠正计划内部引用，并返回完整JSON。只允许修改obligations.requirement_id、relations.subjects及constructions.subject；'
                    '标识必须唯一，关系引用必须对应声明对象，方向必须忠实于原文。不得删除、增添或重排义务和关系，'
                    '不得修改来源、工具、数值、关系类型、未知要求或覆盖声明。没有可确定的对应关系则保持失败，不要猜测。')+
                    '这是唯一一次引用纠正机会；后端仍将重新校验全部来源、合同和实际几何。'},ensure_ascii=False)}])
            correction['corrected_plan']=deepcopy(repaired)
            unchanged=_source_repair_body if source_error else _reference_repair_body
            if unchanged(payload)!=unchanged(repaired):
                raise ValueError(correction_key+'_changed_checks')
            plan=parse_plan(repaired,ledger)
            correction['status']='references_validated'
        plan,review=_review_conflicting_tools(plan,ledger,model)
        stage='measurement'
        report=measure(plan,geometries,ledger,execution_evidence=execution_evidence)
        if review:
            report['tool_review']=review
            if review['status']=='unresolved':report['status']='tool_review_incomplete'
        if correction:report[correction_key]=correction
        return report
    except (ValueError,TypeError,KeyError,RuntimeError) as exc:
        pending=isinstance(exc,AmbiguousMembership)
        if correction and not pending:correction['status']='failed'
        return {'schema':'cad.independent-verification-evidence.v1','mode':'shadow',
                'status':'unavailable','formal_delivery_authorized':False,
                **({'binding_pending':True,'plan':deepcopy(plan),'checks':[],
                    'geometry_hash':geometry_evidence_hash(geometries),'source_revision':ledger['revision_sha256'],
                    'execution_evidence':deepcopy(execution_evidence)} if pending else {}),
                **({'unresolved_plan':deepcopy(payload)} if stage=='incomplete_verification_plan' else {}),
                **({correction_key:correction} if correction else {}),
                'error':{'stage':stage,'type':type(exc).__name__,'message':str(exc),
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
        properties=([*check['expected_mm'],*PRIMITIVE_TOOLS[tool]['verified_properties']]
                    if tool in FIELDS else [tool])
        if 'expected_sweep_degrees' in check:properties.append('sweep_degrees')
        if tool=='construction_step':properties.extend(check['measurements']['expected'])
        if tool=='repetition_measurement':properties.extend([*check['measurements']['expected'],*check['measurements']['verified_properties']])
        evidence.append({'evidence_id':f'check:{index}','tool':tool,
            'requirement_ids':([check['requirement_id']] if 'requirement_id' in check else check['subjects']),
            **{k:deepcopy(check[k]) for k in ('source_id','source_ids','source_evidence','quote','source_refs','scope') if k in check},
            'verified_properties':properties,
            **({k:v for k,v in check['measurements'].items() if k in ('family','rotation_step_degrees')}
               if tool=='repetition_measurement' else {})})
    if _checks_satisfied(report):
        execution=report.get('execution_evidence') or {}
        if (execution.get('completed_steps') and report.get('geometry_hash')
                and _execution_snapshot_matches(execution,report['geometry_hash'])):
            evidence.append({'evidence_id':'candidate_scope','tool':'construction_scope',
                'scope':execution['scope'],'geometry_hash':report['geometry_hash'],
                'requirement_ids':[],'verified_properties':['cad_candidate_only','no_device_execution_in_construction']})
        evidence.append({'evidence_id':'inventory','tool':'object_inventory',
            **deepcopy(report.get('inventory_snapshot') or {}),
            'requirement_ids':[o['requirement_id'] for o in report['plan']['obligations']+report['plan'].get('repetitions',[])],
            'verified_properties':list(NETWORK_INVENTORY if report['plan'].get('repetitions') else INVENTORY_PROPERTIES),
            'counts_by_tool':{**{tool:sum(o['tool']==tool for o in report['plan']['obligations']) for tool in FIELDS
                                  if tool in ('circle','rectangle','line') or any(o['tool']==tool for o in report['plan']['obligations'])},
                              **dict(Counter(o['family'] for o in report['plan'].get('repetitions',[])))}})
    return evidence


def _complete_audit_sources(payload,messages,model):
    """Ask once for absent citations only. Never replace a verdict or evidence."""
    missing={}
    for section in ('unknown_reviews','resolved_unknowns','required_relations'):
        items=payload.get(section)
        if not isinstance(items,list):continue
        for i,item in enumerate(items):
            if isinstance(item,dict) and not any(item.get(k) is not None for k in SourceReference.model_fields):
                missing[f'{section}.{i}']=item
    if not missing:return payload
    refs=model([*messages,{'role':'assistant','content':json.dumps(payload,ensure_ascii=False)},
        {'role':'user','content':'仅补充缺失的原文引用。只返回一个 JSON 对象，键严格为以下路径，值为对应的来源引用对象，'
            '优先使用 {"full_source_id":"实际来源编号"}，跨轮用 source_refs。不要返回完整审查或修改任何判断。路径：'
            +json.dumps(list(missing))}])
    if not isinstance(refs,dict) or refs.keys()!=missing.keys():
        raise ValueError('coverage_source_correction_keys')
    for key,item in missing.items():
        item.update(SourceReference.model_validate(refs[key]).model_dump(exclude_none=True))
    return payload


def audit_coverage(report,ledger,model,*,geometries=None,planning=None):
    """Audit source against planned requirements and executed tool guarantees.

    No generator rationale or candidate numbers enter this model context.
    The evidence index describes only checks already run by the backend;
    source quotes alone never establish semantic coverage.
    """
    result=deepcopy(report)
    # A semantic "unsupported" claim may be a mistaken view of the catalog.
    # Review it only when the actual mathematics and inventory already pass.
    # A missing relation can distinguish equal groups. Publish no partial
    # measurements and require a new relation plus complete same-snapshot replay.
    pending=report.get('binding_pending') is True
    if report.get('status')=='tool_review_incomplete' or (not pending and not _checks_satisfied(result)):return result
    from .cad_requirement_ledger import reviewed_source_checklist
    try:
        if report.get('source_revision') != ledger['revision_sha256']:
            raise ValueError('verification_source_revision_mismatch')
        checklist = reviewed_source_checklist(ledger, planning)
    except ValueError as exc:
        result.update(status='coverage_incomplete', coverage_audit={
            'verdict':'unavailable','stage':'source_binding','error':str(exc)})
        return result
    evidence=_coverage_evidence(report)
    result['coverage_evidence']=evidence
    messages=[{'role':'system','content':
        '你是验收要求遗漏审查员。独立逐句阅读用户原文，再检查验收计划是否完整、忠实。'
        '如有source_checklist，它只列首轮及修复后提出的原文核对线索，不是证据或完整清单。'
        '逐项回到sources确认仍有效的要求，检查遗漏、对象错配和修复丢失。跨轮整段引文须拆回各轮来源。'
        '仅用sources的真实编号引用；仍以完整原文为准，不能按线索猜测未指定的要求。'
        +SOURCE_REVISION_GUIDANCE+
        '直接输出CoverageAudit对象，顶层只含output_schema声明的字段。不要复制接口响应格式的type或response_format。'
        '检查每个对象、数量、尺寸、单位、位置、角色归属及关系。原文quote覆盖整句话不代表这些语义被检查。'
        'compiled_evidence是后端已经执行的检查索引，不是模型自报通过；只可依据其中verified_properties认定工具保障。'
        'repetition_measurement按family只证明已逐项核验的字段及列出的结构属性。核对原文与期望字段、单位、间距基准和数量。'
        'whole_network_binding按scope绑定整图、剩余成员或多个逐组实测且唯一匹配的逻辑组。不能用整体测量替代独立图元或跨组关系证明。'
        '其中straight_line_network证明全部主枝和侧枝为直线；common_center证明共享中心但不证明固定坐标。'
        'paired_side_mirror_symmetry只在每主枝两侧枝且实际镜面对称检查通过后发布；rotation_step_degrees为已核验的旋转对应角步长。'
        '“图案”可以是所要求网络的泛称，不自动增加封闭或填色要求；但原文明确的颜色、位置、面积、额外对象或顺序不能被这个泛称吞掉。'
        '该工具没有证明的属性继续列入遗漏，不能仅凭引用整句或工具运行成功声称全部要求满足。'
        'construction_step是constructions中的明确期望与成功执行事实逐项比较通过的检查，不是原始记录存在性。'
        '核对verification_plan.constructions是否忠实提取原文的操作、段数、类型与闭合要求；未检查字段不能声称匹配。'
        '缺少该检查时不能用最终矩形的四条直边、原始执行记录或虚构execution引用代替；应判incomplete并要求补齐计划。'
        '该检查只证明后端构造过程，不证明设备绘制顺序；只能关联其requirement_ids中的对象。'
        'candidate_scope仅证明本次后端构造限于生成预览候选，不执行设备。原文仅要求预览、不启动小车时，'
        '应依据该证据核对交付范围；若已列为未知，用resolved_unknowns引用candidate_scope。'
        '缺少该证据不得推定满足。不能据此证明设备状态、设备动作、实际轨迹、网页已显示或任何几何属性。'
        'inventory按声明证明整体绑定或单对象一一绑定、数量恰好且无多余图元。'
        'inventory带scope=candidate.geometries时，raw_geometry_count和raw_type_counts统计该数组全部图元，'
        '包括不支持类型、未选中和annotation角色图元，不按三类测量工具过滤。counts_by_tool只是义务分类，不是遍历范围。'
        '几何摘要标识同一实测快照；unexplained_geometry_ids或unsupported_geometry_ids非空时不能声称无额外图元。'
        '清单通过且原始类型仅为已要求的图元时，可证明当前数组没有额外文字或尺寸标注图元，'
        '无需另造文本测量器；这不证明文本内容正确，也不证明网页标签或数组外原始文件内容不存在。'
        '没有明确scope的旧证据不得自动扩展为上述全数组保证。'
        'rectangle检查min_x/min_y/width/height，同时证明轴平行、有效且闭合；circle证明原生闭合圆；line检查两端点。'
        'arc仅证明原生弧和已比较字段，只有sweep_degrees证明逆时针几何跨度，不证明实际遍历方向。astroid_identity与cardioid_identity为实测曲线拟合，'
        '不证明指定生成算法或朝向。普通爱心不能仅以cardioid_identity判定满足。'
        'rectangle的四条直边和四个直角是合并共线采样点后的几何性质，不能据此声称原始分段记录数或构造算法已验证。'
        '对象数量和不要额外辅助图元，可由各对象义务及inventory联合覆盖；单对象闭合由对应工具核验。'
        '对象之间的关系须有目录中的对应检查，包括两圆外切、端点相接以及有序方位。direct_还要求正向对齐。'
        '单个对象闭合不证明两个对象拓扑分离，不能只凭引用整句或尺寸字段认定覆盖关系。'
        '独立闭合对象用independent_closed：不同图元且各自闭合，不禁止边界接触。'
        'separate_closed才额外要求拓扑分离。额外检查已经通过本身不构成无依据假设，不应仅因多测了一项就拒绝正确候选；'
        '但不得把额外假设当成用户要求，不能用额外检查替代原文要求，额外检查失败也不能直接忽略。'
        '原文要求创建先后时用creation_before，后端将查询实际完成步骤；最终几何、模型计划或图元ID大小都不能证明顺序。'
        '它只证明CAD构造顺序，不证明小车实际绘制顺序，后者不能擅自宣称已满足。'
        'required_relations必须逐条列出原文要求的全部受支持对象间关系，包含计划已有以及你认为隐含满足的关系；'
        '每条给原文引用、两个已声明requirement_id和目录内kind。整体方向关系可引用整个重复结构，按全组包围盒比较。'
        +RELATION_GUIDANCE+
        'parallel_strips的包含、内部不交及与圆外切按实际成员测量。组外切只证明至少一处接触且无侵入，不能替代逐条或指定成员相切。'
        '整段可用full_source_id。后端会实际测量，不能因尺寸看来满足就省略。'
        '一段来源用source_id/quote；不相邻或跨轮来源用source_refs逐段列出，不能把分散文字拼成quote。'
        '缺少的关系可由required_relations补查，不必仅为此判incomplete；缺对象、错误数值或其他无法补查的遗漏仍须列入问题。'
        '如果计划的unsupported_requirements其实由已执行保障覆盖，在resolved_unknowns中逐字填写该项requirement，'
        '引用原文source_id/quote及compiled_evidence的evidence_refs；不能仅删除未知。真正不支持的要求保留问题。'
        '若未知项由本次required_relations第i项补查，可引用required_relation:i（从0开始）；'
        '该引用只有实际补测通过后才生效，失败或缺证据不能解除未知。'
        '逐项核对unsupported_requirements是否真是用户要求，不能把未指定的自由选择误作缺失要求。'
        'unknown_reviews中两类判断每项都必须给来源，含requested_unverified。单轮优先填写full_source_id，值为sources中真实编号。'
        'unknown_reviews用于来源判断：not_requested表示通读全部有效原文后确认用户未要求此项，'
        '必须逐字填写requirement、引用相关原文并解释rationale；组间先后不自动规定组内所有对象的相互顺序。'
        'requested_unverified表示原文确有要求但缺少可用证据，该项继续阻止交付；不能因执行困难改判not_requested。'
        '确有要求且已有证据或可补测时，改用resolved_unknowns引用实测或required_relation:i，不与unknown_reviews重复处理同一项。'
        '未要求是独立模型的来源解释，不是几何测量结论；不能删除已有对象义务、关系检查或覆盖实际缺失要求。'
        'complete表示原计划加本次补查要求在语义上覆盖原文，不表示关系已通过；最终以实际工具结果为准。'
        '漏掉任何要求、错误单位、错误对象、擅自假设或实际工具无法核验的要求均判incomplete。'
        '不判断实际图形是否通过。只输出符合schema的JSON；complete必须两个问题列表为空。'},
        {'role':'user','content':json.dumps({'sources':ledger['sources'],'verification_plan':report['plan'],
            **({'source_checklist':checklist} if checklist else {}),
            'measurement_tools':tool_capabilities(),'compiled_evidence':evidence,
            **({'binding_pending':'成员归属不唯一，仅补充原文明确要求的关系。无法区分时保留未知。'} if pending else {}),
            'output_schema':CoverageAudit.model_json_schema()},ensure_ascii=False)}]
    transport=None
    stage='coverage_response'
    try:
        payload=model(messages)
        # The model can echo the transport discriminator alongside
        # the audit. Keep the business schema strict, including nested fields.
        if isinstance(payload,dict) and payload.get('type')=='json_object':
            payload=dict(payload)
            transport={'type':payload.pop('type')}
        if isinstance(payload,dict) and payload:
            # A returned finding with invalid fields is not a provider outage.
            stage='coverage_validation'
            payload=_complete_audit_sources(deepcopy(payload),messages,model)
        audit=CoverageAudit.model_validate(payload).model_dump(mode='json',exclude_none=True)
        stage='coverage_evidence'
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
        required=[_expand_source(item,ledger) for item in audit['required_relations']]
        for relation in required:
            if relation not in plan['relations']:
                additions.append(relation);plan['relations'].append(relation)
        if pending and not additions:
            raise ValueError('unresolved_repetition_membership')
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
            for correction in ('reference_correction','source_correction','schema_correction','tool_review'):
                if report.get(correction):result[correction]=deepcopy(report[correction])
            result['coverage_audit']=audit
            result['coverage_evidence']=_coverage_evidence(result)
            result['verification_plan_before_supplement']=deepcopy(report['plan'])
            result['supplemental_relations']=additions
            result['resolved_unknowns']=audit['resolved_unknowns']
            result['unknown_source_reviews']=deepcopy(audit['unknown_reviews'])
        aliases={}
        for index,relation in enumerate(required):
            check_index=len(plan['obligations'])+len(plan['repetitions'])+plan['relations'].index(relation)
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
        result['coverage_audit']={'verdict':'unavailable','error':str(exc),'stage':stage,
            'prior_status':report['status'],
            **({'source_diagnostic':exc.diagnostic} if hasattr(exc,'diagnostic') else {})}
        result['status']='coverage_incomplete'
    if transport:result['coverage_transport_metadata']=transport
    if checklist:result['source_checklist']=checklist
    return result


def measured_repair_feedback(interpretation, report, ledger):
    """Return actionable observations only. Missing proof is not a geometry error."""
    planning = interpretation.get('unified_planning') or {}
    plan = report.get('plan') or {}
    trial = interpretation.get('trial_result') or {}
    if (planning.get('task') != 'create' or not planning.get('source_obligations')
            or (planning.get('semantic_review') or {}).get('status') not in {'accept','revise'}
            or planning.get('original_request') != '\n'.join(s['text'] for s in ledger['sources'])
            or report.get('source_revision') != ledger['revision_sha256']
            or report.get('geometry_hash') != geometry_evidence_hash(trial.get('geometries') or [])
            or report.get('status') != 'not_satisfied_or_incomplete'
            or (report.get('joint_binding') or {}).get('status')=='no_verified_assignment'
            or plan.get('semantic_coverage') != 'complete' or plan.get('unsupported_requirements')
            or report.get('unbound_requirements') or report.get('unexplained_geometry_ids')
            or not _execution_verified(interpretation)):
        return None
    checks = report['checks']
    if any(c['status'] == 'unverified' for c in checks):
        return None
    failed = [c for c in checks if c['status']=='failed']
    # Some pair tools return only a boolean. Both independently measured
    # operands must be present before that result can guide a replan.
    measured = {c['requirement_id'] for c in checks if c['status']=='passed' and 'requirement_id' in c}
    if not failed or any(not c.get('geometry_ids') or not (
            c.get('actual_mm') or c.get('measurements')
            or (len(c.get('subjects',[]))==2 and set(c['subjects']) <= measured)) for c in failed):
        return None
    return {'failed_checks':failed, 'preserve_checks':[c for c in checks if c['status']=='passed'],
            'output_geometry_ids':trial.get('symbol_table') or {},
            'source_revision':report['source_revision'], 'geometry_hash':report['geometry_hash']}


def adjudicate(interpretation,report):
    """Resolve experimental delivery once, before the existing candidate writer."""
    old=interpretation.get('acceptance_summary') or {}
    interpretation['legacy_acceptance_summary']=deepcopy(old)
    report.update(mode='experimental_delivery',formal_delivery_authorized=False)
    if _independent_acceptance_passes(interpretation,report):
        interpretation['acceptance_summary']={**old,'status':'passed','review_required':False,
            'requirement_coverage':'complete','unknown_requirements':[],'unverified_geometry_ids':[],
            'verified_checks':len(report['checks']),'source':'independent_agent_measured_and_audited'}
        report['formal_delivery_authorized']=True
        return True
    # No independent verdict on a provider/format failure. Preserve a valid
    # legacy result only when no measured counterexample has been produced.
    audit=report.get('coverage_audit') or {}
    unavailable=((report.get('error') or {}).get('stage')=='verification_plan'
                 or (audit.get('stage')=='coverage_response'
                     and audit.get('prior_status')=='compiled_checks_satisfied'
                     and _checks_satisfied(report)
                     and report.get('geometry_hash')==geometry_evidence_hash(
                         (interpretation.get('trial_result') or {}).get('geometries') or [])))
    if (unavailable and old.get('status')=='passed' and not old.get('review_required')
            and old.get('requirement_coverage')=='complete' and not old.get('unknown_requirements')
            and not old.get('unverified_geometry_ids')
            and _execution_verified(interpretation)):
        report['mode']='legacy_retained_independent_unavailable'
        return False
    interpretation['acceptance_summary']={**old,'status':'review_required','review_required':True,
        'source':'independent_review_required','requirement_coverage':'unknown'}
    return False


def _legacy_failure(interpretation):
    old=interpretation.get('acceptance_summary') or {}
    source=interpretation.get('source_acceptance') or {}
    if old.get('failed_checks') or old.get('unresolved_repair_checks') or old.get('status')=='failed':
        return True
    reports=[source]+[v for k,v in source.items() if k.endswith('_acceptance') and isinstance(v,dict)]
    return any(r.get('status')=='failed' or any(isinstance(c,dict) and c.get('status')=='failed'
               for c in r.get('checks') or []) for r in reports)


def _confirm_dimension_scope(interpretation,report):
    """Require both verifiers to measure the same dimension of each actual object."""
    source=interpretation.get('source_acceptance') or {}
    targets=source.get('reviewed_dimension_targets') or {}
    if not targets:return True
    checks=(source.get('final_source_acceptance') or {}).get('checks') or []
    proof=[]
    for field,ids in targets.items():
        for gid in ids:
            facts=[c for c in checks if c.get('field')==field and c.get('geometry_ids')==[gid]
                   and c.get('status')=='passed' and c.get('operator')=='eq']
            observed=[c for c in report['checks'] if c.get('geometry_ids')==[gid]
                      and field in c.get('expected_mm',{}) and field in c.get('actual_mm',{})]
            if (len(facts)!=1 or len(observed)!=1
                    or abs(facts[0]['expected_mm']-observed[0]['expected_mm'][field])>ACCEPTANCE_MM
                    or abs(facts[0]['actual_mm']-observed[0]['actual_mm'][field])>ACCEPTANCE_MM):
                report['binding_error']='unconfirmed_dimension_scope'
                return False
            proof.append({'geometry_id':gid,'field':field,'source_requirement_id':facts[0]['source_requirement_id'],
                          'requirement_id':observed[0]['requirement_id']})
    report['dimension_scope_evidence']=proof
    return True


def _execution_verified(interpretation):
    """Both delivery authorities depend on the same execution and repair checks."""
    trial=interpretation.get('trial_result') or {}
    if (interpretation.get('status')!='ready' or _legacy_failure(interpretation)
            or trial.get('feasibility',{}).get('ok') is not True
            or trial.get('assertions',{}).get('ok') is not True
            or trial.get('constraint_solve',{}).get('verified') is not True):
        return False
    for key in ('structure_validation','composition_validation','local_repair_validation'):
        value=interpretation.get(key) or {}
        if value.get('status') in {'failed','unverified','review_required'} or value.get('verified') is False:
            return False
    return True


def _independent_acceptance_passes(interpretation,report):
    trial=interpretation.get('trial_result') or {}
    audit=report.get('coverage_audit') or {}
    if (not _execution_verified(interpretation) or report.get('status')!='compiled_checks_satisfied'
            or not _checks_satisfied(report)
            or audit.get('verdict')!='complete' or audit.get('missing_requirements') or audit.get('unsupported_claims')
            or report.get('geometry_hash')!=geometry_evidence_hash(trial.get('geometries') or [])):return False
    if not _confirm_dimension_scope(interpretation,report):return False
    # The inventory parser deferred conflicting type-wide dimensions. Require
    # every value in the independently bound measurements, not just a verdict.
    composition=interpretation.get('composition_contract') or {}
    deferred=composition.get('unbound_dimensions',[])
    for field in {f['field'] for f in deferred}:
        tool='circle' if field=='radius' else 'rectangle'
        if composition.get('position_evidence_required')==tool and any(
                not {'center_x','center_y'}<=c['expected_mm'].keys()
                for c in report['checks'] if c['tool']==tool):
            report['binding_error']='missing_object_positions'
            return False
        expected=sorted(f['value_mm'] for f in deferred if f['field']==field)
        measured=sorted(c['actual_mm'][field] for c in report['checks']
                        if c['tool']==tool and c['status']=='passed' and field in c.get('expected_mm',{}))
        if len(measured)!=len(expected) or any(abs(a-b)>ACCEPTANCE_MM for a,b in zip(expected,measured)):
            return False
    grouped=any(c.get('scope')=='logical_group' for c in report['checks'])
    repetition=(interpretation.get('source_acceptance') or {}).get('repetition_acceptance') or {}
    if repetition.get('coverage')=='requires_independent_group_binding':
        expected_groups=repetition['group_measurements']
        standalone=set(repetition.get('standalone_geometry_ids') or [])
        if standalone!={gid for c in report['checks'] if c['tool'] in FIELDS and c['status']=='passed'
                        for gid in c['geometry_ids']}:
            return False
        actual={}
        for c in report['checks']:
            if c['tool']!='repetition_measurement' or c['status']!='passed':continue
            key=c.get('logical_group_id')
            if c.get('scope')=='remaining_geometry' and len(expected_groups)==1:
                key=next(iter(expected_groups))
            if key not in expected_groups or c['measurements']['family'] not in expected_groups[key]['measured_contracts']:
                return False
            actual[key]=set(c['geometry_ids'])
        if not actual or actual!={k:set(v['geometry_ids']) for k,v in expected_groups.items()}:return False
        grouped=True
    if grouped:
        from .logical_topology import geometry_memberships
        if (report.get('execution_evidence') or {}).get('geometry_memberships')!=geometry_memberships(trial.get('logical_objects') or []):
            return False
    if (grouped or any(c['tool'] in {'creation_before','construction_step'} for c in report['checks'])
            or any(e['tool'] in {'construction_step','construction_scope'} for e in report.get('coverage_evidence') or [])):
        if report.get('execution_evidence')!=trial.get('execution_evidence'):return False
    return True
