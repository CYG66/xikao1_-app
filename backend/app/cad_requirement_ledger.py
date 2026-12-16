"""Immutable source ledger; model assumptions never become user requirements."""
from copy import deepcopy
import hashlib
import json
import re


class SourceEvidenceError(ValueError):
    def __init__(self, reason, source_id, fragment_index):
        self.diagnostic={'reason':reason,'source_id':source_id,'fragment_index':fragment_index}
        super().__init__(f'{reason}: source={source_id}, fragment={fragment_index}')


def bind_source_fragments(ledger, references):
    """Bind literal fragments separately; never synthesize a contiguous quote."""
    sources={s['source_id']:s['text'] for s in ledger['sources']}
    evidence=[];errors=[]
    for index,reference in enumerate(references):
        source_id=reference['source_id'];quote=reference['quote']
        if source_id not in sources:
            errors.append({'reason':'unknown_source_id','source_id':source_id,'fragment_index':index,'quote':quote})
            continue
        start=sources[source_id].find(quote) if quote.strip() else -1
        if start<0:
            errors.append({'reason':'nonliteral_source_fragment','source_id':source_id,'fragment_index':index,'quote':quote})
            continue
        evidence.append({'source_id':source_id,'start':start,'end':start+len(quote),'text':quote})
    if errors:
        first=errors[0];error=SourceEvidenceError(first['reason'],first['source_id'],first['fragment_index'])
        error.diagnostic['invalid_fragments']=errors
        raise error
    return evidence


def source_turns(original, followups=(), latest=None):
    """Keep revision order. Only the current turn may already be in the snapshot."""
    turns=[original,*followups]
    if latest and latest.strip() and latest.strip()!=turns[-1].strip():
        turns.append(latest.strip())
    return turns


def project_source_ledger(project, fallback=''):
    """Use the persisted user turns for planning, verification and commit."""
    project=project or {}
    req=project.get('requirements') or {}
    saved=req.get('requirement_ledger') or {}
    original=str(project.get('original_prompt') or fallback)
    turns=source_turns(original,req.get('source_followups') or [])
    missing=project.get('missing_parameters') or []
    if (saved.get('requirement_contract') and saved.get('revision_sha256')==_revision(saved)
            and [s['text'] for s in saved.get('sources',[])]==turns
            and [p.get('field') for p in saved.get('pending_clarifications',[])]==list(missing)):
        return deepcopy(saved)
    return project_requirement_ledger(original,turns[1:],missing=missing,previous=saved)


def project_requirement_ledger(original, followups=(), *, missing=(), previous=None):
    """Retain source-local evidence; never infer global parameter ownership."""
    return finalize_project_ledger(parse_project_turns([original,*followups]),missing,previous)


def parse_project_turns(turns):
    sources,items=[],[]
    for index,text in enumerate(turns):
        source_id=f"user-{index+1}"
        sources.append({"source_id":source_id,"origin":"user","sequence":index+1,
                        "text":text,"sha256":hashlib.sha256(text.encode("utf-8")).hexdigest()})
        for item in evidence_items(text):
            item["source_id"]=source_id
            item["requirement_id"]=f"{source_id}:{item['requirement_id']}"
            items.append(item)
    payload={"schema":"cad.requirement-ledger.v1","sources":sources,"evidence_items":items,
             "coverage":{"status":"partial","note":"逐轮原文完整保存；参数归属未解析时不自动覆盖或宣称已验收"}}
    from .cad_requirement_contract import requirement_contract
    payload['requirement_contract']=requirement_contract(sources)
    return payload


def finalize_project_ledger(payload,missing,previous):
    """Finish the same parsed turns once readiness has been determined."""
    payload={**payload,'model_assumptions':deepcopy((previous or {}).get('model_assumptions',[]))}
    payload['pending_clarifications']=[{'field':field,'status':'pending'} for field in missing]
    payload["revision_sha256"]=_revision(payload)
    # Keep ancestry out of the content hash so identical reconstruction is
    # stable after restart and does not create spurious revisions.
    if previous:
        ancestry=(previous.get("previous_revision_sha256")
            if previous.get("revision_sha256")==payload["revision_sha256"] else previous.get("revision_sha256"))
        if ancestry is not None:payload['previous_revision_sha256']=ancestry
    return payload


def _revision(payload):
    content={k:v for k,v in payload.items() if k not in {"revision_sha256","previous_revision_sha256"}}
    return hashlib.sha256(json.dumps(content,sort_keys=True,ensure_ascii=False).encode("utf-8")).hexdigest()


def candidate_requirement_snapshot(project_ledger, construction_ledger):
    result=deepcopy(project_ledger)
    if not result.get('requirement_contract') or result.get('revision_sha256')!=_revision(result):
        from .cad_requirement_contract import requirement_contract
        result['requirement_contract']=requirement_contract([s for s in result.get('sources',[]) if s.get('origin')=='user'])
    result["model_assumptions"]=deepcopy((construction_ledger or {}).get("model_assumptions",[]))
    for key in ("geometry_acceptance","derived_requirements","source_geometry_acceptance","independent_verification"):
        if key in (construction_ledger or {}):result[key]=deepcopy(construction_ledger[key])
    source_ids=[s["source_id"] for s in result.get("sources",[])]
    for item in result.get("derived_requirements",[]):
        if item.get("source_id") not in source_ids:
            item.pop("source_id",None)
            item["source_ids"]=source_ids.copy()
    result["bound_requirements"]=[]
    for check in (result.get("source_geometry_acceptance") or {}).get("checks",[]):
        evidence=check["source_requirement"]["evidence"]
        matches=[(s,s["text"].find(evidence)) for s in result.get("sources",[]) if evidence in s["text"]]
        if matches:
            source,start=matches[-1]
            result["bound_requirements"].append({"subject":check["subject"],
                "source_id":source["source_id"],"evidence":{"start":start,"end":start+len(evidence),"text":evidence},
                "geometry_ids":deepcopy(check["geometry_ids"]),"verification_status":"passed",
                "object_ids":deepcopy(check.get("object_ids") or []),
                "assembly_ids":deepcopy(check.get("assembly_ids") or []),
                "scope":"explicit_type_coordinates_dimensions_only"})
            binding=result['bound_requirements'][-1]
            binding['dimension_requirements']=[]
            for field,detail in check['source_requirement'].get('dimension_evidence',{}).items():
                fragment=detail['evidence']['text']
                origins=[(s,s['text'].rfind(fragment)) for s in result.get('sources',[]) if fragment in s['text']]
                if origins:
                    origin,offset=origins[-1]
                    binding['dimension_requirements'].append({'field':field,'value_mm':check['source_requirement'][field],
                        'source_id':origin['source_id'],'evidence':{'start':offset,'end':offset+len(fragment),'text':fragment},
                        'verification_status':'passed'})
    result['bound_relations']=[]
    relation_report=(result.get('source_geometry_acceptance') or {}).get('relation_acceptance') or {}
    for check in relation_report.get('checks',[]):
        fragment=check['evidence']['text']
        origins=[(s,s['text'].rfind(fragment)) for s in result.get('sources',[]) if fragment in s['text']]
        if origins:
            origin,start=origins[-1]
            result['bound_relations'].append({'subjects':deepcopy(check['subjects']),'kind':check['kind'],
                'geometry_ids':deepcopy(check['geometry_ids']),'verification_status':check['status'],
                'source_id':origin['source_id'],'evidence':{'start':start,'end':start+len(fragment),'text':fragment},
                'authority':check['authority']})
    result.pop("revision_sha256",None)
    result["revision_sha256"]=_revision(result)
    return result


def attach_independent_verification(ledger, report):
    result=deepcopy(ledger)
    result['independent_verification']=deepcopy(report)
    result['revision_sha256']=_revision(result)
    return result


def attach_source_interpretation(ledger, planning):
    """Preserve model claims and literal provenance; never grant acceptance."""
    result = deepcopy(ledger)
    obligations = planning.get('source_obligations')
    if not obligations:
        return result
    source = planning['original_request']
    context = {'sources':[{'source_id':'planning-request','text':source}]}
    claims = deepcopy(obligations)
    for item in [*claims['objects'], *claims['obligations']]:
        item['source_evidence'] = bind_source_fragments(context, [
            {'source_id':'planning-request','quote':item['source_text']}])[0]
    result['source_interpretation'] = {
        'schema':'cad.source-interpretation.v1', 'authority':'model_interpretation_only',
        'verification_status':'not_checked', 'source_text':source,
        'source_sha256':hashlib.sha256(source.encode('utf-8')).hexdigest(), **claims}
    result['revision_sha256'] = _revision(result)
    return result


def reviewed_source_checklist(ledger, planning):
    """Expose literal review anchors only, never the proposed solution."""
    if not planning or (planning.get('semantic_review') or {}).get('status') not in {'accept','revise'}:
        return []
    source = '\n'.join(s['text'] for s in ledger['sources'])
    if planning.get('original_request') != source:
        raise ValueError('reviewed_request_does_not_match_verification_sources')
    checklist = []
    for key in ('original_source_obligations', 'source_obligations'):
        claims = planning.get(key) or {}
        for item in claims.get('obligations', []):
            anchor = {'kind': item['kind'], 'quote': item['source_text']}
            if anchor not in checklist:
                checklist.append(anchor)
    return checklist


def evidence_items(source):
    """Conservative lexical evidence, never an inferred object assignment.

    Offsets address the immutable input, including when generated context
    summaries are masked. A partial extractor must not claim full coverage.
    """
    text=source
    start=source.find("\n最新已确认要求（")
    if start>=0:
        marker="\n用户逐轮补充的原文约束（按时间排序，后文覆盖同名约束；必须保留全部组成）：\n"
        end=source.find(marker,start)
        end=end+len(marker) if end>=0 else len(source)
        text=source[:start]+" "*(end-start)+source[end:]
    number=r"\d+(?:\.\d+)?"
    unit=r"毫米|厘米|米|mm|cm|m"
    patterns={
        "quantity":r"(?:\d+|[一二两三四五六七八九十]+)\s*(?:个|条|根|片|朵|颗|扇)",
        "dimension":rf"(?:长宽|宽高|宽度|高度|直径|半径|边长|间距|净距|宽|高|长)(?:均|都)?(?:为|是|不超过|至少|最大|最小)?\s*{number}\s*(?:{unit})",
        "position":r"(?:在左|在右|上方|下方|左上|左下|右上|右下|居中|圆心|中心)",
        "orientation":r"逆时针|顺时针|朝向|向上|向下|向左|向右|旋转\s*[-+]?\d+(?:\.\d+)?\s*(?:度|°)",
        "connection":r"不相交|相交|相连|连接|闭合|开口|相切|同心|平行|垂直",
        "units":rf"(?:坐标)?单位(?:为|是|：|:)?\s*(?:{unit})",
    }
    found=[]
    for kind,pattern in patterns.items():
        for match in re.finditer(pattern,text):
            left=max(source.rfind(c,0,match.start()) for c in "，,。；;\n")+1
            ends=[source.find(c,match.end()) for c in "，,。；;\n"]
            right=min((n for n in ends if n>=0),default=len(source))
            found.append({"kind":kind,"source_id":"request",
                          "evidence":{"start":match.start(),"end":match.end(),"text":source[match.start():match.end()]},
                          "clause":source[left:right],"binding_status":"unresolved",
                          "verification_status":"not_checked"})
    found.sort(key=lambda item:(item["evidence"]["start"],item["kind"]))
    for index,item in enumerate(found):item["requirement_id"]=f"req-{index+1}"
    return found


def requirement_ledger(source_text, *, assumptions=(), clarification=None,
                       structure_contract=None, composition_contract=None):
    # Retry feedback is execution evidence, never another user instruction.
    source = source_text.split("\n后端试算反馈：", 1)[0]
    sources = [{"source_id":"request", "origin":"user_request_context",
                "text":source, "sha256":hashlib.sha256(source.encode("utf-8")).hexdigest()}]
    derived = []
    for kind, contract in (("reference_structure",structure_contract),
                           ("explicit_composition",composition_contract)):
        if contract:
            derived.append({"kind":kind,"source_id":"request","value":deepcopy(contract)})
    payload = {"schema":"cad.requirement-ledger.v1", "sources":sources,
               "evidence_items":evidence_items(source),
               "derived_requirements":derived,
               "model_assumptions":[{"origin":"model","text":str(a),"confirmed_by_user":False} for a in assumptions],
               "pending_clarifications":[deepcopy(clarification)] if clarification else [],
               "coverage":{"status":"partial","note":"原文完整留存；尚未逐项结构化所有语义，不代表全部需求已独立验收"}}
    payload["revision_sha256"] = hashlib.sha256(json.dumps(payload,sort_keys=True,ensure_ascii=False).encode("utf-8")).hexdigest()
    return payload


def bind_geometry_acceptance(ledger, composition_contract, geometries, *, evidence_context=None):
    """Bind a supported source contract to measured geometry, not model claims.

    Evidence linkage is weaker than per-item acceptance and is deliberately
    recorded separately. Unsupported semantics remain unverified.
    """
    from .cad_structure_contract import validate_explicit_composition
    result=deepcopy(ledger)
    result["geometry_acceptance"]={"status":"not_checked","checks":[]}
    if composition_contract is not None:
        from .cad_validation_evidence import ConstructionEvidence
        if evidence_context is None:evidence_context=ConstructionEvidence()
        measured=evidence_context.measure(validate_explicit_composition,composition_contract,geometries,evidence_context=evidence_context)
        check_id="source-composition-1"
        result["geometry_acceptance"]={"status":"partial","checks":[{
            "check_id":check_id,"authority":"backend_measured_geometry",
            "contract":deepcopy(composition_contract),"result":measured,
            "geometry_ids":[g["id"] for g in geometries if "id" in g],
            "scope":"supported_composition_contract_only",
        }]}
        evidence=str(composition_contract.get("evidence") or "")
        for item in result["evidence_items"]:
            if item["evidence"]["text"] in evidence:
                item["binding_status"]="evidence_linked"
                item["related_check_ids"]=[check_id]
                # A lexical mention inside a checked contract does not prove
                # the individual requirement's subject or semantic coverage.
    result.pop("revision_sha256",None)
    result["revision_sha256"]=hashlib.sha256(json.dumps(result,sort_keys=True,ensure_ascii=False).encode("utf-8")).hexdigest()
    return result
