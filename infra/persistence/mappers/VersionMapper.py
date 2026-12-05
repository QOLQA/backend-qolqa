from domain.entities.VersionEntity import (
    Column,
    Edge,
    NestedNode,
    Node,
    Position,
    Submodel,
    VersionEntity,
)
from infra.presentation.dtos.version.request import VersionCreateRequest
from infra.presentation.dtos.version.response import VersionResponse


class VersionMapper:
    """Stateless mapper between raw MongoDB dicts, VersionEntity, and DTOs."""

    @staticmethod
    def to_entity(raw: dict) -> VersionEntity:
        """Convert a raw MongoDB dict to a domain VersionEntity.

        Used when Motor returns a plain dict (e.g. from find_one / cursor).
        The whole graph is rebuilt into real dataclasses recursively, because
        ``Submodel(**raw_submodel)`` keeps ``nodes``/``edges`` (and every
        position, column and nested node inside them) as plain dicts, which
        breaks ``to_persistence`` when an unchanged diagram is re-saved.
        """
        submodels = [
            VersionMapper._submodel_to_entity(s) if isinstance(s, dict) else s
            for s in raw.get('submodels') or []
        ]
        return VersionEntity(
            id=str(raw['_id']),
            submodels=submodels,
            description=raw['description'],
            solution_id=str(raw['solution_id']),
        )

    # ------------------------------------------------------------------ #
    # to_entity helpers (raw values → domain dataclasses)                   #
    # ------------------------------------------------------------------ #

    @staticmethod
    def _submodel_to_entity(raw: dict) -> Submodel:
        if isinstance(raw, Submodel):
            return raw
        return Submodel(
            nodes=[VersionMapper._node_to_entity(n) for n in raw.get('nodes') or []],
            edges=[VersionMapper._edge_to_entity(e) for e in raw.get('edges') or []],
        )

    @staticmethod
    def _node_to_entity(raw: dict) -> Node:
        if isinstance(raw, Node):
            return raw
        nested = raw.get('nested_nodes')
        return Node(
            id=raw['id'],
            name=raw['name'],
            type=raw['type'],
            position=VersionMapper._position_to_entity(raw.get('position')),
            cols=[VersionMapper._column_to_entity(c) for c in raw.get('cols') or []],
            nested_nodes=(
                [VersionMapper._nested_node_to_entity(nn) for nn in nested]
                if nested is not None
                else None
            ),
        )

    @staticmethod
    def _edge_to_entity(raw: dict) -> Edge:
        if isinstance(raw, Edge):
            return raw
        return Edge(
            id=raw['id'],
            source=raw['source'],
            target=raw['target'],
            cardinality=raw.get('cardinality', '1 ... 1'),
        )

    @staticmethod
    def _position_to_entity(raw: dict | None) -> Position:
        if isinstance(raw, Position):
            return raw
        raw = raw or {}
        return Position(x=raw.get('x', 0.0), y=raw.get('y', 0.0))

    @staticmethod
    def _column_to_entity(raw: dict) -> Column:
        if isinstance(raw, Column):
            return raw
        return Column(id=raw['id'], name=raw['name'], type=raw['type'])

    @staticmethod
    def _nested_node_to_entity(raw: dict) -> NestedNode:
        if isinstance(raw, NestedNode):
            return raw
        nested = raw.get('nested_nodes')
        return NestedNode(
            id=raw['id'],
            name=raw['name'],
            cols=[VersionMapper._column_to_entity(c) for c in raw.get('cols') or []],
            nested_nodes=(
                [VersionMapper._nested_node_to_entity(child) for child in nested]
                if nested is not None
                else None
            ),
            cardinality=raw.get('cardinality', '1 ... 1'),
        )

    @staticmethod
    def from_create_request(request: VersionCreateRequest) -> dict:
        """Convert a VersionCreateRequest DTO to a MongoDB-insertable dict."""
        return {
            'submodels': [s.model_dump() for s in request.submodels],
            'description': request.description,
            'solution_id': request.solution_id,
        }

    @staticmethod
    def to_response(entity: VersionEntity) -> VersionResponse:
        """Convert a domain VersionEntity to a VersionResponse DTO."""
        return VersionResponse(
            id=entity.id,
            submodels=entity.submodels,
            description=entity.description,
            solution_id=entity.solution_id,
        )

    @staticmethod
    def to_persistence(entity: VersionEntity) -> dict:
        """Convert a domain VersionEntity to a MongoDB-insertable/upsertable dict."""
        return {
            'submodels': [
                {
                    'nodes': [
                        {
                            'id': n.id,
                            'name': n.name,
                            'type': n.type,
                            'position': {'x': n.position.x, 'y': n.position.y},
                            'cols': [
                                {'id': c.id, 'name': c.name, 'type': c.type}
                                for c in n.cols
                            ],
                            'nested_nodes': [
                                VersionMapper._nested_node_to_dict(nn)
                                for nn in (n.nested_nodes or [])
                            ],
                        }
                        for n in sm.nodes
                    ],
                    'edges': [
                        {'id': e.id, 'source': e.source, 'target': e.target, 'cardinality': e.cardinality}
                        for e in sm.edges
                    ],
                }
                for sm in entity.submodels
            ],
            'description': entity.description,
            'solution_id': entity.solution_id,
        }

    @staticmethod
    def _nested_node_to_dict(nn: NestedNode) -> dict:
        return {
            'id': nn.id,
            'name': nn.name,
            'cols': [
                {'id': c.id, 'name': c.name, 'type': c.type}
                for c in nn.cols
            ],
            'nested_nodes': [VersionMapper._nested_node_to_dict(child) for child in (nn.nested_nodes or [])],
            'cardinality': nn.cardinality,
        }
