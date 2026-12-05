"""Regression tests for ``VersionMapper.to_entity``.

Production bug: renaming a version (``PATCH /solutions/{sid}/versions/{vid}``
with only ``{"description": "x"}``) returned HTTP 500 from
``VersionMapper.to_persistence``: ``AttributeError: 'dict' object has no
attribute 'id'``. ``to_entity`` built ``Submodel(**s)`` from the raw MongoDB
document, but ``Submodel``/``Node``/``Edge``/``Position``/``Column``/
``NestedNode`` are plain dataclasses, so nested values stayed raw dicts. A
full-diagram PATCH only worked because Pydantic built real instances from the
request body.

These tests exercise the mapper through its public interface: every level of
the graph must be typed, and the mapper must not change the stored format.
"""
import pytest

from domain.entities.VersionEntity import (
    Column,
    Edge,
    NestedNode,
    Node,
    Position,
    Submodel,
    VersionEntity,
)
from infra.persistence.mappers.VersionMapper import VersionMapper

SOLUTION_ID = "64b000000000000000000001"

# A stored version document as Motor returns it (nested_nodes non-empty).
RAW_VERSION = {
    "_id": "64b000000000000000000002",
    "submodels": [
        {
            "nodes": [
                {
                    "id": "node-1",
                    "name": "User",
                    "type": "entity",
                    "position": {"x": 10.0, "y": 20.0},
                    "cols": [{"id": "col-1", "name": "id", "type": "int"}],
                    "nested_nodes": [
                        {
                            "id": "nested-1",
                            "name": "Address",
                            "cols": [{"id": "col-2", "name": "city", "type": "str"}],
                            "nested_nodes": [
                                {
                                    "id": "nested-2",
                                    "name": "Geo",
                                    "cols": [],
                                    "nested_nodes": [],
                                    "cardinality": "1 ... 1",
                                }
                            ],
                            "cardinality": "1 ... N",
                        }
                    ],
                }
            ],
            "edges": [
                {
                    "id": "edge-1",
                    "source": "node-1",
                    "target": "node-1",
                    "cardinality": "1 ... 1",
                }
            ],
        }
    ],
    "description": "version 1",
    "solution_id": SOLUTION_ID,
}


@pytest.mark.unit
class TestVersionMapperToEntity:
    """``to_entity`` must rebuild the whole typed object graph."""

    def test_builds_typed_instances_at_every_level(self):
        """Raw dict → VersionEntity with real dataclass instances all the way down."""
        entity = VersionMapper.to_entity(RAW_VERSION)

        assert isinstance(entity, VersionEntity)
        assert entity.id == "64b000000000000000000002"
        assert entity.description == "version 1"
        assert entity.solution_id == SOLUTION_ID

        submodel = entity.submodels[0]
        assert isinstance(submodel, Submodel)

        node = submodel.nodes[0]
        assert isinstance(node, Node)
        assert isinstance(node.position, Position)
        assert node.position.x == 10.0
        assert node.position.y == 20.0
        assert isinstance(node.cols[0], Column)
        assert (node.cols[0].id, node.cols[0].name, node.cols[0].type) == ("col-1", "id", "int")

        nested = node.nested_nodes[0]
        assert isinstance(nested, NestedNode)
        assert isinstance(nested.cols[0], Column)
        assert nested.cardinality == "1 ... N"

        deepest = nested.nested_nodes[0]
        assert isinstance(deepest, NestedNode)
        assert deepest.id == "nested-2"
        assert deepest.nested_nodes == []

        edge = submodel.edges[0]
        assert isinstance(edge, Edge)
        assert (edge.id, edge.source, edge.target) == ("edge-1", "node-1", "node-1")
        assert edge.cardinality == "1 ... 1"

    def test_round_trip_preserves_the_stored_document(self):
        """Raw → to_entity → to_persistence reproduces the raw document exactly."""
        persisted = VersionMapper.to_persistence(VersionMapper.to_entity(RAW_VERSION))

        assert persisted == {
            "submodels": RAW_VERSION["submodels"],
            "description": RAW_VERSION["description"],
            "solution_id": RAW_VERSION["solution_id"],
        }

    def test_legacy_document_without_nested_nodes_maps_with_defaults(self):
        """Older documents miss optional fields: use dataclass defaults, drop nothing."""
        legacy = {
            "_id": "64b000000000000000000003",
            "submodels": [
                {
                    "nodes": [
                        {
                            "id": "node-1",
                            "name": "User",
                            "type": "entity",
                            "position": {"x": 1.0, "y": 2.0},
                            "cols": [],
                        }
                    ],
                    "edges": [{"id": "edge-1", "source": "node-1", "target": "node-1"}],
                }
            ],
            "description": "legacy",
            "solution_id": SOLUTION_ID,
        }

        entity = VersionMapper.to_entity(legacy)

        node = entity.submodels[0].nodes[0]
        assert isinstance(node, Node)
        assert node.nested_nodes is None
        assert entity.submodels[0].edges[0].cardinality == "1 ... 1"

        # Writing the mapped entity must not drop anything and keeps the same
        # shape to_persistence always produced (missing nested_nodes → []).
        persisted = VersionMapper.to_persistence(entity)
        persisted_node = persisted["submodels"][0]["nodes"][0]
        assert persisted_node["nested_nodes"] == []
        assert persisted_node["cols"] == []
        assert persisted_node["position"] == {"x": 1.0, "y": 2.0}
        assert persisted["submodels"][0]["edges"] == [
            {"id": "edge-1", "source": "node-1", "target": "node-1", "cardinality": "1 ... 1"}
        ]
        assert persisted["description"] == "legacy"
