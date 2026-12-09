"""Shared codec for the diagram graph.

Templates and versions store the exact same graph (``Submodel`` → ``Node``/
``Edge`` → ``Position``/``Column``/``NestedNode``). VersionMapper and
TemplateMapper both delegate here so the stored shape has a single owner and a
diagram read from one collection can be written to the other unchanged.

The graph is made of plain dataclasses, so ``Submodel(**raw)`` would keep every
nested value as a ``dict`` and break the typed entity. These functions rebuild
the whole graph recursively on read and flatten it back to plain BSON-ready
data on write.
"""
from domain.entities.VersionEntity import (
    Column,
    Edge,
    NestedNode,
    Node,
    Position,
    Submodel,
)

# ---------------------------------------------------------------------- #
# Raw → domain                                                            #
# ---------------------------------------------------------------------- #


def submodels_to_entity(raw_submodels: list[dict | Submodel] | None) -> list[Submodel]:
    """Rebuild a list of stored submodels into typed ``Submodel`` instances."""
    return [submodel_to_entity(raw) for raw in raw_submodels or []]


def submodel_to_entity(raw: dict | Submodel) -> Submodel:
    """Rebuild one stored submodel, typing every nested value."""
    if isinstance(raw, Submodel):
        return raw
    return Submodel(
        nodes=[_node_to_entity(node) for node in raw.get('nodes') or []],
        edges=[_edge_to_entity(edge) for edge in raw.get('edges') or []],
    )


def _node_to_entity(raw: dict | Node) -> Node:
    if isinstance(raw, Node):
        return raw
    nested = raw.get('nested_nodes')
    return Node(
        id=raw['id'],
        name=raw['name'],
        type=raw['type'],
        position=_position_to_entity(raw.get('position')),
        cols=[_column_to_entity(col) for col in raw.get('cols') or []],
        nested_nodes=(
            [_nested_node_to_entity(nn) for nn in nested]
            if nested is not None
            else None
        ),
    )


def _edge_to_entity(raw: dict | Edge) -> Edge:
    if isinstance(raw, Edge):
        return raw
    return Edge(
        id=raw['id'],
        source=raw['source'],
        target=raw['target'],
        cardinality=raw.get('cardinality', '1 ... 1'),
    )


def _position_to_entity(raw: dict | Position | None) -> Position:
    if isinstance(raw, Position):
        return raw
    raw = raw or {}
    return Position(x=raw.get('x', 0.0), y=raw.get('y', 0.0))


def _column_to_entity(raw: dict | Column) -> Column:
    if isinstance(raw, Column):
        return raw
    return Column(id=raw['id'], name=raw['name'], type=raw['type'])


def _nested_node_to_entity(raw: dict | NestedNode) -> NestedNode:
    if isinstance(raw, NestedNode):
        return raw
    nested = raw.get('nested_nodes')
    return NestedNode(
        id=raw['id'],
        name=raw['name'],
        cols=[_column_to_entity(col) for col in raw.get('cols') or []],
        nested_nodes=(
            [_nested_node_to_entity(child) for child in nested]
            if nested is not None
            else None
        ),
        cardinality=raw.get('cardinality', '1 ... 1'),
    )


# ---------------------------------------------------------------------- #
# Domain → BSON                                                           #
# ---------------------------------------------------------------------- #


def submodels_to_dict(submodels: list[Submodel]) -> list[dict]:
    """Flatten a list of typed submodels into plain BSON-ready data."""
    return [submodel_to_dict(submodel) for submodel in submodels]


def submodel_to_dict(submodel: Submodel) -> dict:
    """Flatten one typed submodel into plain BSON-ready data."""
    return {
        'nodes': [_node_to_dict(node) for node in submodel.nodes],
        'edges': [
            {
                'id': edge.id,
                'source': edge.source,
                'target': edge.target,
                'cardinality': edge.cardinality,
            }
            for edge in submodel.edges
        ],
    }


def _node_to_dict(node: Node) -> dict:
    return {
        'id': node.id,
        'name': node.name,
        'type': node.type,
        'position': {'x': node.position.x, 'y': node.position.y},
        'cols': [_column_to_dict(col) for col in node.cols],
        'nested_nodes': [
            _nested_node_to_dict(nn) for nn in (node.nested_nodes or [])
        ],
    }


def _column_to_dict(col: Column) -> dict:
    return {'id': col.id, 'name': col.name, 'type': col.type}


def _nested_node_to_dict(nested: NestedNode) -> dict:
    return {
        'id': nested.id,
        'name': nested.name,
        'cols': [_column_to_dict(col) for col in nested.cols],
        'nested_nodes': [
            _nested_node_to_dict(child) for child in (nested.nested_nodes or [])
        ],
        'cardinality': nested.cardinality,
    }
