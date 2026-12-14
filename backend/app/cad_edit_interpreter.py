"""Strict model-output adapter for CAD edit language outside rule coverage."""

from __future__ import annotations
from .cad_length_units import length_factors

from copy import deepcopy
import math
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .cad_edit_intent import build_cad_edit_intent


class StructuredCadTarget(BaseModel):
    # Advertise the same conditional fields enforced by validate_scope_fields;
    # otherwise the planner sees count=1 as a valid substitute for identity.
    model_config = ConfigDict(extra="forbid", json_schema_extra={'allOf':[
        {'if':{'properties':{'scope':{'const':scope}}},
         'then':{'required':fields, 'properties':properties}}
        for scope,fields,properties in [
            ('instance',['instance_ids'],{'instance_ids':{'minItems':1}}),
            ('logical_object',['position'],{'position':{'type':'string'}}),
            ('semantic',['semantic'],{'semantic':{'type':'string'}}),
            ('attribute',['attribute','value'],{'attribute':{'type':'string'},'value':{'type':['string','integer']}}),
            ('reference',['reference'],{'reference':{'type':'string'}})]]})

    scope: Literal["instance", "logical_object", "semantic", "attribute", "selection", "reference", "unresolved"]
    reference: Literal['recent_copy', 'active', 'original_selection', 'copy_step'] | None = None
    step_index: int | None = Field(default=None, ge=0, le=6, strict=True,
        description='Only for copy_step. Zero-based index of an earlier duplicate in edit_chain.')
    instance_ids: list[int] = Field(default_factory=list, max_length=50)
    position: Literal["middle", "left", "right", "top", "bottom"] | None = None
    count: int | None = Field(default=None, ge=1, le=50)
    object_type: Literal[
        "parking_space", "room", "basketball_court", "badminton_court"
    ] | None = None
    semantic: Literal["center_circle", "outer_frame", "center_line"] | None = None
    attribute: Literal["geometry_type", "layer_id", "path_semantic"] | None = None
    value: str | int | None = None

    @model_validator(mode="after")
    def validate_scope_fields(self) -> "StructuredCadTarget":
        if len(self.instance_ids) != len(set(self.instance_ids)) or any(
            value < 1 for value in self.instance_ids
        ):
            raise ValueError("instance IDs must be unique positive integers")
        if self.scope == "instance" and not self.instance_ids:
            raise ValueError("instance target requires instance_ids")
        if self.scope == 'reference' and self.reference is None:
            raise ValueError('reference target requires a reference kind')
        if (self.reference=='copy_step') != (self.step_index is not None):
            raise ValueError('copy_step requires an explicit step_index')
        if self.reference in {'copy_step','original_selection'} and self.scope!='reference':
            raise ValueError('chain references require reference scope')
        if self.scope == "logical_object" and self.position is None:
            raise ValueError("logical object target requires position")
        if self.scope == "semantic" and self.semantic is None:
            raise ValueError("semantic target requires semantic")
        if self.scope == "attribute" and (
            self.attribute is None or self.value is None
        ):
            raise ValueError("attribute target requires attribute and value")
        return self


class StructuredCadParameters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dx_mm: float | None = Field(default=None, allow_inf_nan=False)
    dy_mm: float | None = Field(default=None, allow_inf_nan=False)
    coordinate_frame: Literal["drawing", "vehicle", "object_local"] | None = None
    angle_degrees: float | None = Field(default=None, ge=-3600, le=3600)
    pivot: Literal[
        "instance_center", "each_instance_center", "group_center", "origin"
    ] | None = None
    factor: float | None = Field(default=None, ge=0.05, le=20)
    dimension: Literal["width", "height", "radius"] | None = None
    value_mm: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    resize_anchor: Literal['center','lower_left','lower_right','upper_left','upper_right'] | None = None
    direction: Literal["left", "right", "up", "down"] | None = None
    distance_mm: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    placement: Literal["offset", "gap"] | None = Field(default=None,
        description='复制距离的基准：offset为源图形与副本中心的位移，gap为沿指定方向的边缘净间距；明确的圆心距离或边缘净间距不能混用。')
    alignment: Literal[
        "left", "right", "top", "bottom", "horizontal_center", "vertical_center"
    ] | None = None
    reference_instance: int | None = Field(default=None, ge=1, le=50)
    mirror_axis: Literal["vertical", "horizontal"] | None = None
    mirror_coordinate_mm: float | None = Field(default=None, allow_inf_nan=False)
    keep_source: bool | None = None
    offset_side: Literal["inside", "outside"] | None = None
    array_mode: Literal["rectangular", "polar"] | None = None
    rows: int | None = Field(default=None, ge=1, le=20)
    columns: int | None = Field(default=None, ge=1, le=20)
    row_spacing_mm: float | None = Field(default=None, gt=0)
    column_spacing_mm: float | None = Field(default=None, gt=0)
    count: int | None = Field(default=None, ge=2, le=50)
    constraint_type: Literal[
        "parallel", "concentric", "tangent", "equal", "perpendicular"
    ] | None = None


class StructuredCadInterpretation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["cad.language-interpretation.v1"]
    is_cad_edit: bool
    operation: Literal[
        "translate", "rotate", "scale", "resize", "duplicate", "align",
        "delete", "retain", "mirror", "offset", "array", "constraint",
    ] | None = None
    target: StructuredCadTarget | None = None
    reference_target: StructuredCadTarget | None = Field(default=None,
        description='逻辑对象同心/等尺寸或中心Y对齐时的固定参考对象，scope=logical_object且必须唯一。实例参考仍用parameters.reference_instance。')
    parameters: StructuredCadParameters = Field(default_factory=StructuredCadParameters)
    assumptions: list[str] = Field(default_factory=list, max_length=10)
    constraints: list[dict[str, Any]] = Field(default_factory=list, max_length=20)
    evidence_text: list[str] = Field(min_length=1, max_length=6)
    confidence: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def validate_edit_fields(self) -> "StructuredCadInterpretation":
        if self.is_cad_edit and (self.operation is None or self.target is None):
            raise ValueError("CAD edit requires operation and target")
        if self.reference_target is not None:
            if self.reference_target.scope!='logical_object' or self.reference_target.count not in {None,1}:
                raise ValueError('reference_target requires exactly one logical object')
            if not (self.operation=='constraint' and self.parameters.constraint_type in {'concentric','equal'}
                    or self.operation=='align' and self.parameters.alignment=='horizontal_center'):
                raise ValueError('reference_target is supported for concentric/equal and horizontal_center only')
        return self


_OPERATION_MARKERS = {
    "translate": ("移动", "平移", "挪", "偏移", "移到", "移至"),
    "rotate": ("旋转", "转动"),
    "scale": ("缩放", "放大", "缩小", "扩大", "收缩"),
    "resize": ("宽度", "高度", "半径", "尺寸", "改宽", "改高"),
    "duplicate": ("复制", "拷贝", "再生成一个", "再来一个"),
    "align": ("对齐", "齐平", "排齐"),
    "delete": ("删除", "删掉", "移除", "去掉"),
    "retain": ("只保留", "仅保留"),
    "mirror": ("镜像", "翻转", "翻面", "对称复制"),
    "offset": ("偏移", "等距", "内缩", "外扩"),
    "array": ("阵列", "排成", "排布", "复制成"),
    "constraint": ("同心", "相切", "平行", "垂直", "一样大", "相等"),
}
_FORBIDDEN_GEOMETRY_KEYS = {
    "x", "y", "z", "start", "end", "center", "vertices", "control_points",
    "geometries", "geometry", "drawing", "lines",
}
_CHINESE_DIGITS = {
    "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
    "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
}


def _numbered_instances(text: str) -> set[int]:
    result: set[int] = set()
    for raw in re.findall(r"第\s*(\d+|[一二两三四五六七八九十]+)\s*(?:个|组|座|块|片|条)?", text):
        if raw.isdigit():
            result.add(int(raw))
        elif raw == "十":
            result.add(10)
        elif raw.startswith("十") and len(raw) == 2:
            result.add(10 + _CHINESE_DIGITS.get(raw[1], 0))
        elif raw.endswith("十") and len(raw) == 2:
            result.add(_CHINESE_DIGITS.get(raw[0], 0) * 10)
        elif len(raw) == 1 and raw in _CHINESE_DIGITS:
            result.add(_CHINESE_DIGITS[raw])
    return result


def _distance_values_mm(text: str) -> list[float]:
    scales = length_factors('mm', float_values=True)
    return [
        float(number) * scales[unit.lower()]
        for number, unit in re.findall(
            r"(\d+(?:\.\d+)?)\s*(厘米|毫米|cm|mm|米|m)", text.lower()
        )
    ]


def _contains_number(values: list[float], expected: float) -> bool:
    return any(math.isclose(abs(value), abs(expected), abs_tol=1e-6) for value in values)


def _direction_grounded(text: str, parameters: dict[str, Any]) -> bool:
    dx = parameters.get("dx_mm")
    dy = parameters.get("dy_mm")
    if not isinstance(dx, (int, float)) or not isinstance(dy, (int, float)):
        return True
    frame = parameters.get("coordinate_frame", "drawing")
    compact = "".join(text.lower().split())
    if frame == "vehicle":
        x_positive = ("前" in compact)
        x_negative = ("后" in compact)
    else:
        x_positive = any(value in compact for value in (
            "向右", "往右", "右移", "向东", "往东", "水平正向", "水平方向正向",
        ))
        x_negative = any(value in compact for value in (
            "向左", "往左", "左移", "向西", "往西", "水平负向", "水平方向负向",
        ))
    y_positive = any(value in compact for value in (
        "向上", "往上", "上移", "向北", "往北", "垂直正向", "竖直正向",
    ))
    y_negative = any(value in compact for value in (
        "向下", "往下", "下移", "向南", "往南", "垂直负向", "竖直负向",
    ))
    return (
        (math.isclose(float(dx), 0.0) or (x_positive if dx > 0 else x_negative))
        and (math.isclose(float(dy), 0.0) or (y_positive if dy > 0 else y_negative))
    )


def _ground_interpretation(
    parsed: StructuredCadInterpretation, source_text: str
) -> dict[str, Any]:
    target = parsed.target
    parameters = parsed.parameters.model_dump(mode="python", exclude_none=True)
    checks: list[dict[str, Any]] = []

    def check(claim: str, ok: bool, observed: Any) -> None:
        checks.append({"claim": claim, "verified": ok, "observed": observed})

    explicit_instances = _numbered_instances(source_text)
    if target is not None:
        check(
            "target.resolved",
            target.scope not in {"unresolved", "selection"},
            target.scope,
        )
    if target is not None and target.instance_ids:
        check(
            "target.instance_ids",
            set(target.instance_ids).issubset(explicit_instances),
            sorted(explicit_instances),
        )
    if target is not None and target.scope == 'reference':
        from .cad_target_resolver import recent_creation_selector, active_target_reference
        grounded = (recent_creation_selector(source_text) is not None if target.reference == 'recent_copy'
                    else active_target_reference(source_text))
        check('target.reference', grounded, target.reference)
    if target is not None and target.scope == "logical_object":
        aliases = {
            "middle": ("中间", "中央", "正中"),
            "left": ("左侧", "左边", "最左"),
            "right": ("右侧", "右边", "最右"),
            "top": ("上方", "上面", "最上"),
            "bottom": ("下方", "下面", "最下"),
        }
        check(
            "target.position",
            any(value in source_text for value in aliases.get(str(target.position), ())),
            target.position,
        )
    if target is not None and target.scope == "semantic":
        aliases = {
            "center_circle": ("中心圆", "中圈", "中心的圆"),
            "outer_frame": ("外框", "边框", "外围轮廓"),
            "center_line": ("中线", "中心线"),
        }
        check(
            "target.semantic",
            any(value in source_text for value in aliases.get(str(target.semantic), ())),
            target.semantic,
        )
    if target is not None and target.scope == "attribute":
        attribute_evidence = {
            "layer_id": "图层" in source_text,
            "geometry_type": any(value in source_text for value in (
                "直线", "线段", "折线", "多段线", "圆", "圆弧", "椭圆", "样条", "文字",
            )),
            "path_semantic": any(value in source_text for value in (
                "喷墨", "喷涂", "打印路径", "参考线", "辅助线", "标注",
                "忽略", "不打印", "跳过", "空行", "行走路径",
            )) or bool(re.search(r'\b(?:DRAW|TRAVEL|SKIP|AUXILIARY)\b', source_text)),
        }
        check(
            "target.attribute", attribute_evidence.get(str(target.attribute), False),
            target.attribute,
        )
        if target.attribute == "path_semantic":
            aliases = {
                "DRAW": ("喷墨", "喷涂", "打印路径"),
                "TRAVEL": ("参考线", "空行", "行走路径"),
                "SKIP": ("忽略", "跳过", "不打印"),
                "AUXILIARY": ("辅助线", "参考线", "标注"),
                "printing": ("喷墨", "喷涂", "打印路径"),
                "reference": ("参考线", "辅助线"),
                "annotation": ("标注",),
                "ignored": ("忽略", "跳过", "不打印"),
            }
            value = str(target.value)
            words = aliases.get(value, ())
            check("target.path_semantic_value",
                  bool(words) and (any(word in source_text for word in words)
                                   or bool(re.search(r'(?<![A-Za-z])'+re.escape(value)+r'(?![A-Za-z])', source_text))),
                  value)

    distances = _distance_values_mm(source_text)
    if parsed.operation == "translate":
        from .incremental_cad import explicit_translation_components
        bound = explicit_translation_components(source_text)
        if bound is not None:
            dx, dy, frame = bound
            binding_verified = all(isinstance(parameters.get(key), (int, float))
                      and math.isclose(float(parameters[key]), expected, abs_tol=1e-6)
                      for key, expected in (('dx_mm', dx), ('dy_mm', dy)))
            binding_verified = binding_verified and (parameters.get('coordinate_frame') or 'drawing') == frame
            check('parameters.translation_binding', binding_verified,
                  {'dx_mm': dx, 'dy_mm': dy, 'coordinate_frame': frame})
        nonzero = [
            float(value) for value in (parameters.get("dx_mm"), parameters.get("dy_mm"))
            if isinstance(value, (int, float)) and not math.isclose(float(value), 0.0)
        ]
        if nonzero:
            check(
                "parameters.translation_distance",
                binding_verified if bound is not None else all(_contains_number(distances, value) for value in nonzero),
                distances,
            )
            check(
                "parameters.translation_direction",
                _direction_grounded(source_text, parameters),
                {"dx_mm": parameters.get("dx_mm"), "dy_mm": parameters.get("dy_mm")},
            )
    if parsed.operation == "rotate" and parameters.get("angle_degrees") is not None:
        from .incremental_cad import _batch_rotation_pivot
        source_pivot = _batch_rotation_pivot(source_text)
        if source_pivot == 'origin' or parameters.get('pivot') == 'origin':
            check('parameters.rotation_origin', source_pivot == parameters.get('pivot'), source_pivot)
        angles = [float(value) for value in re.findall(r"(\d+(?:\.\d+)?)\s*度", source_text)]
        check(
            "parameters.angle_degrees",
            _contains_number(angles, float(parameters["angle_degrees"])),
            angles,
        )
    if parsed.operation == "scale" and parameters.get("factor") is not None:
        factors = [float(value) for value in re.findall(r"(\d+(?:\.\d+)?)\s*倍", source_text)]
        check("parameters.factor", _contains_number(factors, float(parameters["factor"])), factors)
    if parsed.operation == "resize" and parameters.get("value_mm") is not None:
        if parameters.get('resize_anchor') is not None:
            from .cad_edit_intent import resize_anchor_from_text
            check('parameters.resize_anchor',resize_anchor_from_text(source_text)==parameters['resize_anchor'],parameters['resize_anchor'])
        check(
            "parameters.value_mm",
            _contains_number(distances, float(parameters["value_mm"])),
            distances,
        )
    if parsed.operation == "duplicate" and parameters.get("distance_mm") is not None:
        check(
            "parameters.distance_mm",
            _contains_number(distances, float(parameters["distance_mm"])),
            distances,
        )
        from .incremental_cad import explicit_translation_components, translation_direction_vector
        displacement=explicit_translation_components(source_text)
        if displacement is not None:
            directions={'left':'左','right':'右','up':'上','down':'下'}
            unit_vector=translation_direction_vector(directions[parameters['direction']]) if parameters.get('direction') in directions else None
            actual=([v*parameters['distance_mm'] for v in unit_vector] if unit_vector else None)
            expected=list(displacement[:2])
            check('parameters.copy_displacement',actual is not None and parameters.get('placement')=='offset'
                  and (parameters.get('coordinate_frame') or 'drawing')==displacement[2]
                  and all(math.isclose(a,b,abs_tol=1e-6) for a,b in zip(actual,expected)),
                  {'actual_mm':actual,'expected_mm':expected,'placement':parameters.get('placement')})
    if parsed.operation == "align" and parameters.get("reference_instance") is not None:
        check(
            "parameters.reference_instance",
            int(parameters["reference_instance"]) in explicit_instances,
            sorted(explicit_instances),
        )
    failures = [item for item in checks if item["verified"] is not True]
    return {"verified": not failures, "checks": checks, "failures": failures}


def _contains_forbidden_geometry(value: Any) -> bool:
    if isinstance(value, dict):
        if any(str(key).lower() in _FORBIDDEN_GEOMETRY_KEYS for key in value):
            return True
        return any(_contains_forbidden_geometry(item) for item in value.values())
    if isinstance(value, list):
        return any(_contains_forbidden_geometry(item) for item in value)
    return False


def _legacy_target(target: StructuredCadTarget) -> dict[str, Any]:
    result: dict[str, Any] = {}
    if target.instance_ids:
        if len(target.instance_ids) == 1:
            result["instance"] = target.instance_ids[0]
        else:
            result["instances"] = list(target.instance_ids)
    if target.scope == "logical_object":
        result["logical_object_selector"] = {
            "position": target.position,
            **({"count": target.count} if target.count is not None else {}),
            **({"object_type": target.object_type} if target.object_type else {}),
        }
    elif target.scope == "semantic":
        semantic = {
            "center_circle": "中心圆",
            "outer_frame": "外框",
            "center_line": "中线",
        }[str(target.semantic)]
        result["selector"] = {
            "kind": "semantic_within_target",
            "semantic": semantic,
        }
    elif target.scope == "attribute":
        attribute = str(target.attribute)
        from .cad_import import PATH_SEMANTIC_TO_ROLE
        exact_path = attribute == "path_semantic" and target.value in PATH_SEMANTIC_TO_ROLE
        result["selector"] = {
            "kind": "attribute",
            "attribute": "semantic" if attribute == "path_semantic" and not exact_path else attribute,
            "value": target.value,
        }
    return result


def _normalize_duplicate_parameters(parameters, source_text, *, semantic_reviewed=False):
    """Canonicalize equivalent copy plans using the existing source parser.

    A vector is a centre displacement, never an edge gap. Supplied claims
    must agree; only an evidenced zero axis or placement may be completed.
    """
    from .incremental_cad import parse_incremental_edit
    source = {} if semantic_reviewed else parse_incremental_edit(source_text) or {}
    if source.get('operation') != 'duplicate':
        source = {}
    original = parameters.model_dump(exclude_none=True)
    if semantic_reviewed and parameters.coordinate_frame not in {None,'drawing'}:
        return None
    vector = None
    if parameters.dx_mm is not None or parameters.dy_mm is not None:
        dx, dy = parameters.dx_mm, parameters.dy_mm
        if source.get('placement') == 'offset':
            if dx is None and source.get('direction') in {'上','下'}:dx = 0.0
            if dy is None and source.get('direction') in {'左','右'}:dy = 0.0
        if (dx is not None and dy is not None and ((dx == 0) != (dy == 0))
                and parameters.coordinate_frame in {None, 'drawing'}):
            direction = ('right' if dx > 0 else 'left') if dy == 0 else ('up' if dy > 0 else 'down')
            distance = abs(dx or dy)
            if ((parameters.direction is not None and parameters.direction != direction)
                    or (parameters.distance_mm is not None and not math.isclose(parameters.distance_mm, distance, abs_tol=1e-6))
                    or parameters.placement not in {None, 'offset'}):
                return None
            vector = {'dx_mm':dx, 'dy_mm':dy, 'coordinate_frame':'drawing'}
            parameters = parameters.model_copy(update={'direction':direction, 'distance_mm':distance,
                                                       'placement':'offset', 'dx_mm':None, 'dy_mm':None})
        elif semantic_reviewed or any(value is not None for value in (parameters.direction, parameters.distance_mm, parameters.placement)):
            # Do not let a scalar plan silently discard an unsupported vector.
            return None
    directions = {'left':'左', 'right':'右', 'up':'上', 'down':'下'}
    inferred = (parameters.placement is None and parameters.distance_mm is not None
                and directions.get(parameters.direction) == source.get('direction')
                and source.get('placement') in {'offset','gap'}
                and math.isclose(parameters.distance_mm, source.get('distance_mm', -1), abs_tol=1e-6))
    if inferred:
        parameters = parameters.model_copy(update={'placement':source['placement']})
    if semantic_reviewed and any(value is None for value in
            (parameters.direction,parameters.distance_mm,parameters.placement)):
        return None
    return parameters, source, vector, {'original_parameters':original, 'inferred_placement':bool(inferred)}


def parse_structured_cad_interpretation(
    payload: dict[str, Any], source_text: str, *, canvas_target: dict[str, Any] | None = None,
    semantic_reviewed: bool = False,
    target_geometries: list[dict[str, Any]] | None = None,
    reference_targets: dict[str, Any] | None = None,
    logical_objects: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """Validate model output and convert it to the deterministic executor shape."""
    try:
        parsed = StructuredCadInterpretation.model_validate(payload)
    except (TypeError, ValueError):
        return None
    if not parsed.is_cad_edit or parsed.operation is None or parsed.target is None:
        return None
    binding=(canvas_target or {}).get('target_resolution') or {}
    canvas_bound=(binding.get('status')=='resolved' and binding.get('reason')=='canvas_selection'
                  and bool(binding.get('geometry_ids')))
    # Only the unified planner + separate semantic review may own source
    # interpretation here. Actual selection and mathematical execution remain
    # deterministic. Every operation already in this schema uses the same
    # reviewed source authority; supported execution is still decided below.
    resolved_binding=None
    if semantic_reviewed and parsed.target.scope=='logical_object':
        if logical_objects is None or target_geometries is None:return None
        from .cad_target_resolver import resolve_logical_object_target
        resolved_binding=resolve_logical_object_target(_legacy_target(parsed.target)['logical_object_selector'],logical_objects)
        if resolved_binding.get('status')!='resolved':return None
        if parsed.target.count is not None and len(resolved_binding.get('object_ids') or [])!=parsed.target.count:
            return None
        ids=set(resolved_binding.get('geometry_ids') or [])
        if not ids or not ids.issubset({g['id'] for g in target_geometries}):return None
        if canvas_bound and ids!=set(binding['geometry_ids']):return None
        resolved_binding={**resolved_binding,'scope':'logical_object'}
    if parsed.target.reference in {'copy_step','original_selection'} and not semantic_reviewed:
        return None
    if semantic_reviewed and parsed.target.scope=='reference':
        from .cad_target_resolver import resolve_cad_target
        reference=(reference_targets or {}).get(parsed.target.reference) or {}
        if reference.get('status')!='resolved' or target_geometries is None:return None
        spec=({'geometry_ids':reference.get('geometry_ids')} if reference.get('scope')=='geometry' else
              {'instances':reference.get('instance_ids')} if reference.get('scope')=='instance' else
              {'logical_object_ids':reference.get('object_ids') or [reference.get('object_id')],
               'geometry_ids':reference.get('geometry_ids')} if reference.get('scope')=='logical_object' else {})
        if not spec:return None
        resolved_binding=resolve_cad_target(spec,target_geometries,logical_objects=logical_objects)
        if resolved_binding.get('status')!='resolved':return None
        if canvas_bound and set(binding['geometry_ids'])!=set(resolved_binding.get('geometry_ids') or []):return None
    if semantic_reviewed and target_geometries is not None and (parsed.target.scope=='instance' or
            parsed.target.scope=='attribute' and parsed.target.attribute=='geometry_type'):
        from .cad_target_resolver import resolve_cad_target
        spec=(_legacy_target(parsed.target) if parsed.target.scope=='instance' else
              {'selector':{'kind':'unique_geometry_type','geometry_type':parsed.target.value}})
        resolved_binding=resolve_cad_target(spec,target_geometries)
        if resolved_binding.get('status')!='resolved':
            if parsed.target.scope=='instance':return None
            resolved_binding=None
        # Attribute language migration currently covers a unique real object;
        # plural attribute scope needs an explicit cardinality contract first.
        if resolved_binding and parsed.target.scope=='attribute' and len(resolved_binding.get('geometry_ids') or [])!=1:
            resolved_binding=None
    if semantic_reviewed and target_geometries is not None and parsed.target.scope in {'semantic','attribute'}:
        from .incremental_cad import resolve_edit_selector
        target_spec = _legacy_target(parsed.target)
        selector_scene = target_geometries
        if parsed.target.scope=='attribute' and parsed.target.instance_ids:
            from .cad_target_resolver import resolve_cad_target
            instances = resolve_cad_target({'instances':parsed.target.instance_ids},target_geometries)
            if instances.get('status')!='resolved':
                return None
            selector_scene = [g for g in target_geometries
                if g.get('template_instance') in parsed.target.instance_ids]
        # Reuse the executor's metadata/catalog selector. The model supplies
        # meaning; real membership and per-instance ambiguity stay here.
        if resolve_edit_selector(selector_scene, target_spec) is not None:
            return None
        ids = list(target_spec.get('geometry_ids') or [])
        expected_count = (len(parsed.target.instance_ids) if parsed.target.scope=='semantic'
                          else parsed.target.count or 1)
        if not ids:
            return None
        if len(ids) != expected_count:
            return None
        else:
            resolved_binding = {'status':'resolved','scope':'geometry','geometry_ids':ids,
                'reason':'existing_catalog_selector','confidence':1.0}
        if canvas_bound and set(ids) != set(binding['geometry_ids']):
            return None
    reviewed = (semantic_reviewed and ((canvas_bound and parsed.target.scope == 'selection') or resolved_binding is not None))
    if semantic_reviewed and not reviewed:
        # An unresolved identity/cardinality is a binding question, not a
        # reason to run the same request through the legacy language lexer.
        return None
    reference_role=None
    if parsed.reference_target is not None:
        if (not reviewed or parsed.reference_target.scope!='logical_object' or parsed.reference_target.count not in {None,1}
                or logical_objects is None or target_geometries is None):
            return None
        if not (parsed.operation=='constraint' and parsed.parameters.constraint_type in {'concentric','equal'}
                or parsed.operation=='align' and parsed.parameters.alignment=='horizontal_center'):
            return None
        from .cad_target_resolver import resolve_logical_object_target
        reference_role=resolve_logical_object_target(_legacy_target(parsed.reference_target)['logical_object_selector'],logical_objects)
        object_ids=reference_role.get('object_ids') or []
        actual_ids=set(reference_role.get('geometry_ids') or [])
        selected_ids=set((resolved_binding or binding).get('geometry_ids') or [])
        if (reference_role.get('status')!='resolved' or len(object_ids)!=1 or not actual_ids
                or not actual_ids.issubset(selected_ids)
                or not actual_ids.issubset({g['id'] for g in target_geometries})):
            return None
    compact_source = "".join(source_text.lower().split())
    evidence = ["".join(value.lower().split()) for value in parsed.evidence_text]
    if any(not value or value not in compact_source for value in evidence):
        return None
    if not reviewed and not any(marker in source_text for marker in _OPERATION_MARKERS[parsed.operation]):
        return None
    translation_representation=None
    copy_representation=None
    copy_source={}
    copy_normalization=None
    if parsed.operation == 'translate' and not reviewed:
        # A missing zero axis is safe only when the source fixes the complete
        # displacement. Never infer an omitted nonzero component.
        from .incremental_cad import explicit_translation_components
        displacement=explicit_translation_components(source_text)
        if displacement is not None:
            updates={key:0.0 for key,value in zip(('dx_mm','dy_mm'),displacement[:2])
                     if getattr(parsed.parameters,key) is None and value==0
                     and any(getattr(parsed.parameters,k) is not None for k in ('dx_mm','dy_mm'))}
            if updates:
                parsed=parsed.model_copy(update={'parameters':parsed.parameters.model_copy(update=updates)})
    if (parsed.operation=='translate' and parsed.parameters.direction is not None
            and parsed.parameters.distance_mm is not None
            and any(getattr(parsed.parameters,k) is not None for k in ('dx_mm','dy_mm'))):
        from .incremental_cad import translation_direction_vector
        direction={'left':'左','right':'右','up':'上','down':'下'}[parsed.parameters.direction]
        vector=tuple(v*parsed.parameters.distance_mm for v in translation_direction_vector(direction))
        if any(getattr(parsed.parameters,k) is not None
               and not math.isclose(getattr(parsed.parameters,k),v,abs_tol=1e-6)
               for k,v in zip(('dx_mm','dy_mm'),vector)):
            return None
        translation_representation={'direction':parsed.parameters.direction,'distance_mm':parsed.parameters.distance_mm}
        parsed=parsed.model_copy(update={'parameters':parsed.parameters.model_copy(update={
            'dx_mm':vector[0],'dy_mm':vector[1],'direction':None,'distance_mm':None})})
    if (parsed.operation=='translate' and parsed.parameters.dx_mm is None and parsed.parameters.dy_mm is None
            and parsed.parameters.direction is not None and parsed.parameters.distance_mm is not None):
        from .incremental_cad import translation_direction_vector
        direction={'left':'左','right':'右','up':'上','down':'下'}[parsed.parameters.direction]
        vx,vy=translation_direction_vector(direction)
        translation_representation={'direction':parsed.parameters.direction,'distance_mm':parsed.parameters.distance_mm}
        parsed=parsed.model_copy(update={'parameters':parsed.parameters.model_copy(update={
            'dx_mm':vx*parsed.parameters.distance_mm,'dy_mm':vy*parsed.parameters.distance_mm,
            'direction':None,'distance_mm':None})})
    if parsed.operation == 'duplicate':
        normalized = _normalize_duplicate_parameters(parsed.parameters, source_text,semantic_reviewed=reviewed)
        if normalized is None:return None
        parameters,copy_source,copy_representation,copy_normalization = normalized
        parsed = parsed.model_copy(update={'parameters':parameters})
    raw = parsed.model_dump(mode="python", exclude_none=True)
    if _contains_forbidden_geometry(raw.get("constraints")):
        return None
    parameters = raw.get("parameters") or {}
    dimension_map = {"width": "宽度", "height": "高度", "radius": "半径"}
    direction_map = {"left": "左", "right": "右", "up": "上", "down": "下"}
    alignment_map = {
        "left": "左", "right": "右", "top": "顶部", "bottom": "底部",
        "horizontal_center": "水平居中", "vertical_center": "垂直居中",
    }
    if parameters.get("dimension") in dimension_map:
        parameters["dimension"] = dimension_map[parameters["dimension"]]
    if parameters.get("direction") in direction_map:
        parameters["direction"] = direction_map[parameters["direction"]]
    if parameters.get("alignment") in alignment_map:
        parameters["alignment"] = alignment_map[parameters["alignment"]]
    if parsed.operation=='resize' and not reviewed:
        from .cad_edit_intent import resize_anchor_from_text
        anchor=resize_anchor_from_text(source_text)
        if anchor=='conflicting':return None
        if anchor:
            if parameters.get('resize_anchor') not in {None,anchor}:return None
            parameters['resize_anchor']=anchor
    binding=(canvas_target or {}).get('target_resolution') or {}
    canvas_bound=(binding.get('status')=='resolved' and binding.get('reason')=='canvas_selection'
                  and bool(binding.get('geometry_ids')))
    edit = {
        "operation": parsed.operation,
        **(deepcopy(canvas_target) if canvas_bound else _legacy_target(parsed.target)),
        **deepcopy(parameters),
        "assumptions": list(parsed.assumptions),
        "constraints": deepcopy(parsed.constraints),
    }
    if reviewed and resolved_binding and (resolved_binding.get('scope')!='logical_object' or parsed.target.scope=='reference'):
        from .cad_target_resolver import bind_resolved_target
        bind_resolved_target(edit,resolved_binding)
        edit.pop('selector',None)
    if not reviewed and parsed.target.scope == 'reference' and parsed.target.reference == 'recent_copy':
        from .cad_target_resolver import recent_creation_selector
        edit['recent_creation'] = recent_creation_selector(source_text)
    if reference_role:
        edit['reference_logical_object_id']=reference_role['object_ids'][0]
    intent = build_cad_edit_intent(source_text, edit)
    grounding = ({'verified':True,'checks':[], 'failures':[],
                  'authority':'unified_model_semantic_review',
                  'scope':'source_interpretation_not_geometric_acceptance'}
                 if reviewed else _ground_interpretation(parsed, source_text))
    if reference_role:
        grounding['reference_role_binding']=deepcopy(reference_role)
    if reviewed and resolved_binding:
        grounding['checks'].append({'claim':'target.actual_scene_binding','verified':True,'observed':deepcopy(resolved_binding)})
        if parsed.target.scope=='reference':
            grounding['reference_binding']=deepcopy((reference_targets or {})[parsed.target.reference])
    if parsed.operation == 'duplicate':
        additional=[]
        if copy_source.get('placement'):
            directions={'left':'左','right':'右','up':'上','down':'下'}
            claims={'direction':directions.get(parsed.parameters.direction),
                    'distance_mm':parsed.parameters.distance_mm,'placement':parsed.parameters.placement}
            for key,value in claims.items():
                expected=copy_source.get(key)
                verified=(math.isclose(value,expected,abs_tol=1e-6)
                          if key=='distance_mm' and value is not None and expected is not None
                          else value==expected)
                additional.append({'claim':'parameters.copy_source_'+key,'verified':verified,
                                   'observed':value,'expected':expected})
        elif copy_representation is not None:
            additional.append({'claim':('parameters.copy_vector_consistency' if reviewed else 'parameters.copy_vector_direction'),
                'verified':True if reviewed else _direction_grounded(source_text,copy_representation),'observed':copy_representation})
        grounding['checks'].extend(additional)
        grounding['failures']=[c for c in grounding['checks'] if c['verified'] is not True]
        grounding['verified']=not grounding['failures']
    if canvas_bound:
        # The existing canvas binder is the target authority. Keep rejected
        # model target claims visible, without discarding parameter checks.
        superseded=[c for c in grounding['checks'] if c['claim'].startswith('target.')]
        checks=[c for c in grounding['checks'] if not c['claim'].startswith('target.')]
        checks.append({'claim':'target.canvas_selection','verified':True,'observed':deepcopy(binding)})
        failures=[c for c in checks if c['verified'] is not True]
        grounding={**grounding,'verified':not failures,'checks':checks,'failures':failures,
                   'superseded_target_checks':superseded}
    intent["confidence"] = (
        min(float(parsed.confidence), float(intent["confidence"]))
        if grounding["verified"] else 0.0
    )
    intent["parser"] = "model_structured_fallback"
    intent["evidence_text"] = list(parsed.evidence_text)
    intent["grounding"] = grounding
    if translation_representation is not None:
        intent['translation_representation']=translation_representation
    if copy_representation is not None:
        intent['copy_representation']=copy_representation
    if copy_normalization is not None:
        intent['copy_normalization']=copy_normalization
    return edit, intent
