"""Deterministic entity/constraint graph for whole-sketch CAD solving.

The graph is a transport-neutral description of which geometries a constraint
set couples.  It is deliberately independent of PlaneGCS: the production
solver uses it to decide the connected components that must be registered in
one sketch, while the worker remains the only process that imports a native
solver.  No geometry is mutated here.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ConstraintGraphEdge:
    """One binary constraint edge between two concrete geometry ids."""

    constraint_id: str
    kind: str
    target_ref: str
    reference_ref: str
    target_geometry_id: int
    reference_geometry_id: int
    constraint: Any = field(repr=False, compare=False)


@dataclass(frozen=True)
class ConstraintGraphComponent:
    """A connected component solved as one simultaneous sketch."""

    component_id: str
    geometry_ids: tuple[int, ...]
    target_geometry_ids: frozenset[int]
    edges: tuple[ConstraintGraphEdge, ...]

    @property
    def constraint_ids(self) -> tuple[str, ...]:
        return tuple(edge.constraint_id for edge in self.edges)

    def summary(self) -> dict[str, Any]:
        return {
            "component_id": self.component_id,
            "geometry_ids": list(self.geometry_ids),
            "target_geometry_ids": sorted(self.target_geometry_ids),
            "fixed_geometry_ids": sorted(
                set(self.geometry_ids) - set(self.target_geometry_ids)
            ),
            "constraint_ids": list(self.constraint_ids),
            "constraint_count": len(self.edges),
        }


@dataclass(frozen=True)
class ConstraintGraph:
    """All constraint edges and their deterministic connected components."""

    geometry_ids: tuple[int, ...]
    edges: tuple[ConstraintGraphEdge, ...]
    components: tuple[ConstraintGraphComponent, ...]

    def summary(self) -> dict[str, Any]:
        involved = {
            geometry_id
            for component in self.components
            for geometry_id in component.geometry_ids
        }
        return {
            "schema": "cad.constraint-graph.v1",
            "geometry_count": len(self.geometry_ids),
            "involved_geometry_ids": sorted(involved),
            "uninvolved_geometry_ids": sorted(set(self.geometry_ids) - involved),
            "edge_count": len(self.edges),
            "component_count": len(self.components),
            "components": [component.summary() for component in self.components],
        }


def build_constraint_graph(
    geometry_ids: list[int] | tuple[int, ...],
    edges: list[ConstraintGraphEdge] | tuple[ConstraintGraphEdge, ...],
) -> ConstraintGraph:
    """Build connected components with a deterministic union-find.

    Constraint order is preserved inside each component.  Component ids are
    derived from sorted geometry ids, so the same geometry/constraint set always
    produces the same request and report regardless of input ordering.
    """
    known = {int(value) for value in geometry_ids}
    if len(known) != len(geometry_ids):
        raise ValueError("constraint graph geometry ids must be unique")
    parent = {geometry_id: geometry_id for geometry_id in known}

    def find(value: int) -> int:
        while parent[value] != value:
            parent[value] = parent[parent[value]]
            value = parent[value]
        return value

    def union(left: int, right: int) -> None:
        left_root, right_root = find(left), find(right)
        if left_root == right_root:
            return
        if left_root < right_root:
            parent[right_root] = left_root
        else:
            parent[left_root] = right_root

    for edge in edges:
        left, right = int(edge.target_geometry_id), int(edge.reference_geometry_id)
        if left not in known or right not in known:
            raise ValueError(
                f"constraint {edge.constraint_id!r} references a geometry outside the graph"
            )
        union(left, right)

    grouped: dict[int, list[ConstraintGraphEdge]] = {}
    for edge in edges:
        grouped.setdefault(find(int(edge.target_geometry_id)), []).append(edge)

    components: list[ConstraintGraphComponent] = []
    for root in sorted(grouped):
        component_edges = tuple(grouped[root])
        component_ids = sorted({
            int(value)
            for edge in component_edges
            for value in (edge.target_geometry_id, edge.reference_geometry_id)
        })
        target_ids = frozenset(int(edge.target_geometry_id) for edge in component_edges)
        component_id = "component:" + "-".join(str(value) for value in component_ids)
        components.append(ConstraintGraphComponent(
            component_id=component_id,
            geometry_ids=tuple(component_ids),
            target_geometry_ids=target_ids,
            edges=component_edges,
        ))

    return ConstraintGraph(
        geometry_ids=tuple(sorted(known)),
        edges=tuple(edges),
        components=tuple(components),
    )
