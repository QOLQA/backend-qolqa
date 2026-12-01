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

DEFAULT_CARDINALITY = "1 ... 1"


class VersionMapper:
    """Stateless mapper between raw MongoDB dicts, VersionEntity, and DTOs."""

    @staticmethod
    def to_entity(raw: dict) -> VersionEntity:
        """Convert a raw MongoDB dict to a domain VersionEntity.

        Used when Motor returns a plain dict (e.g. from find_one / cursor). The
        whole diagram is rebuilt as value objects, so the entity can be saved
        again or summarised without touching raw dicts.
        """
        submodels = [
            VersionMapper._submodel_from_raw(s) if isinstance(s, dict) else s
            for s in raw.get('submodels', [])
        ]
        return VersionEntity(
            id=str(raw['_id']),
            submodels=submodels,
            description=raw['description'],
            solution_id=str(raw['solution_id']),
        )

    @staticmethod
    def _submodel_from_raw(raw: dict) -> Submodel:
        return Submodel(
            nodes=[VersionMapper._node_from_raw(n) for n in raw.get('nodes', [])],
            edges=[
                Edge(
                    id=str(e['id']),
                    source=str(e['source']),
                    target=str(e['target']),
                    cardinality=e.get('cardinality') or DEFAULT_CARDINALITY,
                )
                for e in raw.get('edges', [])
            ],
        )

    @staticmethod
    def _node_from_raw(raw: dict) -> Node:
        position = raw.get('position') or {}
        return Node(
            id=str(raw['id']),
            name=raw['name'],
            type=raw.get('type', 'table'),
            position=Position(x=position.get('x', 0), y=position.get('y', 0)),
            cols=[VersionMapper._column_from_raw(c) for c in raw.get('cols', [])],
            nested_nodes=[VersionMapper._nested_node_from_raw(nn) for nn in raw.get('nested_nodes') or []],
        )

    @staticmethod
    def _nested_node_from_raw(raw: dict) -> NestedNode:
        return NestedNode(
            id=str(raw['id']),
            name=raw['name'],
            cols=[VersionMapper._column_from_raw(c) for c in raw.get('cols', [])],
            nested_nodes=[VersionMapper._nested_node_from_raw(nn) for nn in raw.get('nested_nodes') or []],
            cardinality=raw.get('cardinality') or DEFAULT_CARDINALITY,
        )

    @staticmethod
    def _column_from_raw(raw: dict) -> Column:
        return Column(id=str(raw['id']), name=raw['name'], type=raw['type'])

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
