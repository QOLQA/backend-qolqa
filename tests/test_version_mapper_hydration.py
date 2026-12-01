"""
VersionMapper.to_entity must rebuild the whole diagram as domain value objects,
so a version read from MongoDB can be saved again and summarised as a preview.
"""
import pytest
from bson import ObjectId

from domain.entities.SolutionPreview import SolutionPreview
from domain.entities.VersionEntity import Column, Edge, NestedNode, Node, Position
from infra.persistence.mappers import VersionMapper

RAW_VERSION = {
    "_id": ObjectId(),
    "description": "project v1.0",
    "solution_id": "507f1f77bcf86cd799439022",
    "submodels": [{
        "nodes": [
            {
                "id": "users",
                "name": "users",
                "type": "table",
                "position": {"x": 10.5, "y": 20},
                "cols": [{"id": "c1", "name": "users_id", "type": "PRIMARY_KEY"}],
                "nested_nodes": [{
                    "id": "address",
                    "name": "address",
                    "cols": [{"id": "c2", "name": "city", "type": "string"}],
                    "nested_nodes": [],
                    "cardinality": "1 ... n",
                }],
            },
            {"id": "orders", "name": "orders", "type": "table", "position": {"x": 300, "y": 0}, "cols": []},
        ],
        "edges": [{"id": "e1", "source": "orders", "target": "users", "cardinality": "n ... 1"}],
    }],
}


@pytest.mark.unit
class TestVersionMapperHydration:

    def test_builds_nested_value_objects(self):
        version = VersionMapper.to_entity(RAW_VERSION)

        [submodel] = version.submodels
        users = submodel.nodes[0]
        assert isinstance(users, Node)
        assert isinstance(users.position, Position)
        assert isinstance(users.cols[0], Column)
        assert isinstance(users.nested_nodes[0], NestedNode)
        assert users.nested_nodes[0].cardinality == "1 ... n"
        assert isinstance(submodel.edges[0], Edge)
        assert submodel.edges[0].cardinality == "n ... 1"

    def test_version_read_from_storage_can_be_written_back(self):
        version = VersionMapper.to_entity(RAW_VERSION)

        stored = VersionMapper.to_persistence(version)

        assert stored["submodels"][0]["nodes"][0]["nested_nodes"][0]["cols"][0]["name"] == "city"
        assert stored["submodels"][0]["edges"][0]["source"] == "orders"

    def test_version_read_from_storage_gives_a_preview(self):
        preview = SolutionPreview.from_submodels(VersionMapper.to_entity(RAW_VERSION).submodels)

        assert [n.id for n in preview.nodes] == ["users", "orders"]
        assert preview.nodes[0].nested_rows == 2
