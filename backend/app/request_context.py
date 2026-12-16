from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Iterator
import hashlib
import json
from copy import deepcopy
import uuid


def effective_variant_id(route, project):
    return ((route.get('drawing_selection') or {}).get('variant_id')
            or route.get('selected_variant_id') or (project or {}).get('design_base_variant_id')
            or (project or {}).get('selected_variant_id'))


def _variant_evidence(variant):
    from .cad_candidate_state import geometry_evidence_hash
    from .logical_topology import logical_graph_fingerprint
    return {'geometry':geometry_evidence_hash(variant.get('geometries') or []),
            'graph':logical_graph_fingerprint(variant.get('logical_objects'),variant.get('topology'))}


def build_execution_context(message, route, project_id, project, *, conversation_id=None, variant_id=None):
    """Freeze a new request after routing; never repair a persisted task."""
    from .cad_requirement_contract import (project_requirement_state,
        requirement_contract, build_requirement_source_index)
    selection=deepcopy(route.get('drawing_selection'))
    explicit=effective_variant_id(route,None)
    source=explicit or variant_id or effective_variant_id(route,project)
    parent=next((v for v in (project or {}).get('variants',[]) if source and v.get('id')==source),None)
    snapshot={'request_id':str(uuid.uuid4()),'conversation_id':conversation_id,
        'schema':'cad.execution-context.v1','project_id':project_id,
        'source_variant_id':source,
        'route_variant_id':route.get('selected_variant_id'),
        'implicit_variant':not (explicit or variant_id),
        'source_evidence':_variant_evidence(parent) if parent else None,
        'drawing_selection':selection,'operation':route.get('operation'),
        'decision_source':route.get('decision_source'),
        'requirement_state':project_requirement_state(project) if project else None,
        'requirements':deepcopy((project or {}).get('requirements') or {}),
        'constraints':deepcopy((project or {}).get('constraints') or {})}
    contract=requirement_contract([{'source_id':f'user:{i}','text':s} for i,s in enumerate(
        (project or {}).get('requirements',{}).get('source_texts') or [message])])
    snapshot['contract_version']=hashlib.sha256(json.dumps(contract,ensure_ascii=False,
        sort_keys=True,default=str).encode()).hexdigest()
    snapshot['source_index']=build_requirement_source_index(contract,request_id=snapshot['request_id'],
        project_id=project_id,contract_version=snapshot['contract_version'])
    snapshot['sha256']=hashlib.sha256(json.dumps(snapshot,ensure_ascii=False,sort_keys=True,
        separators=(',',':'),default=str).encode('utf-8')).hexdigest()
    return snapshot


def execution_context_stale_reason(snapshot, route, project_id, project):
    from .cad_requirement_contract import project_requirement_state
    if not execution_context_is_valid(snapshot,stringify=True):return 'snapshot_integrity'
    if (snapshot.get('project_id')!=project_id or snapshot.get('operation')!=route.get('operation')
            or snapshot.get('drawing_selection')!=route.get('drawing_selection')):
        return 'route_binding_changed'
    if snapshot.get('project_id'):
        if callable(project):project=project()
        if not project:return 'project_missing'
        if project_requirement_state(project)!=snapshot.get('requirement_state'):return 'requirements_changed'
        source=snapshot.get('source_variant_id')
        if 'route_variant_id' in snapshot and route.get('selected_variant_id')!=snapshot['route_variant_id']:
            return 'route_binding_changed'
        if snapshot.get('implicit_variant') and effective_variant_id(route,project)!=source:
            return 'source_variant_changed'
        if source:
            parent=next((v for v in project.get('variants') or [] if v.get('id')==source),None)
            if not parent:return 'source_variant_missing'
            if snapshot.get('source_evidence') and _variant_evidence(parent)!=snapshot['source_evidence']:
                return 'source_geometry_or_graph_changed'
    return None

_REQUEST_EXECUTION_CONTEXT = ContextVar('request_execution_context', default=None)


def set_request_execution_context(value):
    return _REQUEST_EXECUTION_CONTEXT.set(value)


def reset_request_execution_context(token):
    _REQUEST_EXECUTION_CONTEXT.reset(token)


@contextmanager
def request_execution_scope(value):
    token = set_request_execution_context(value)
    try:
        yield value
    finally:
        reset_request_execution_context(token)


def iterate_in_execution_scope(iterator, snapshot, *, user_id=None):
    """Bind only while advancing/closing, never hold tokens across yield."""
    from contextlib import nullcontext
    try:
        while True:
            with request_execution_scope(snapshot), agent_user_scope(user_id) if user_id is not None else nullcontext():
                try:event=next(iterator)
                except StopIteration:return
            yield event
    finally:
        if hasattr(iterator,'close'):
            with request_execution_scope(snapshot), agent_user_scope(user_id) if user_id is not None else nullcontext():
                iterator.close()


def execution_context_is_valid(snapshot, *, stringify: bool = False) -> bool:
    """Check the existing request digest without leaking malformed input errors.

    Prepared HTTP routes historically stringify opaque values; persisted
    confirmations and resumes use strict JSON. Keep that distinction explicit.
    """
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get('sha256'), str):
        return False
    try:
        unsigned = {k: v for k, v in snapshot.items() if k != 'sha256'}
        options = {'default': str} if stringify else {}
        encoded = json.dumps(unsigned, ensure_ascii=False, sort_keys=True,
                             separators=(',', ':'), **options).encode('utf-8')
        return snapshot['sha256'] == hashlib.sha256(encoded).hexdigest()
    except (TypeError, ValueError, RecursionError, OverflowError):
        return False


_agent_user_id: ContextVar[str] = ContextVar(
    "agent_user_id", default="local-default"
)


def current_agent_user_id() -> str:
    return _agent_user_id.get()


def bind_agent_user_id(user_id: str | None) -> str:
    """Bind an owner for the current synchronous execution segment."""
    normalized = (user_id or "local-default").strip() or "local-default"
    _agent_user_id.set(normalized[:128])
    return normalized[:128]


@contextmanager
def agent_user_scope(user_id: str | None) -> Iterator[str]:
    """Bind the authenticated/request owner without storing it on a singleton."""
    normalized = (user_id or "local-default").strip() or "local-default"
    token = _agent_user_id.set(normalized[:128])
    try:
        yield normalized[:128]
    finally:
        _agent_user_id.reset(token)
