"""Mapper tests for the ``templates`` collection (S1).

``TemplateMapper`` owns the whole Template graph, exactly like ``VersionMapper``
owns the version graph: a stored/JSON dict must become real dataclasses
(``TemplateVersion`` → ``Submodel`` → ``Node`` → ``Position``/``Column`` →
``NestedNode`` and ``Edge``), and writing it back must not change the stored
shape. ``from_dict`` is the seed entry point: the same JSON a maintainer edits
must be validated by the domain model before anything is written.
"""
from datetime import UTC, datetime

import pytest
from bson import ObjectId

from domain.entities.TemplateEntity import (
    TemplateEntity,
    TemplateQuery,
    TemplateSummary,
    TemplateVersion,
)
from domain.entities.VersionEntity import (
    Column,
    Edge,
    NestedNode,
    Node,
    Position,
    Submodel,
)
from infra.persistence.mappers.TemplateMapper import TemplateMapper
from infra.persistence.mappers.VersionMapper import VersionMapper

CREATED_AT = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
UPDATED_AT = datetime(2026, 2, 3, 4, 5, 6, tzinfo=UTC)

# A stored template document / seed JSON as loaded from MongoDB or a file.
RAW_TEMPLATE = {
    "slug": "ecommerce",
    "name": "E-commerce simple",
    "description": "Productos, clientes, pedidos y pagos",
    "order": 1,
    "is_active": True,
    "versions": [
        {
            "description": "project v1.0",
            "submodels": [
                {
                    "nodes": [
                        {
                            "id": "node-customers",
                            "name": "customers",
                            "type": "entity",
                            "position": {"x": 10.0, "y": 20.0},
                            "cols": [{"id": "col-1", "name": "id", "type": "int"}],
                            "nested_nodes": [],
                        },
                        {
                            "id": "node-orders",
                            "name": "orders",
                            "type": "entity",
                            "position": {"x": 200.0, "y": 20.0},
                            "cols": [{"id": "col-2", "name": "customer_id", "type": "int"}],
                            "nested_nodes": [
                                {
                                    "id": "nested-1",
                                    "name": "address",
                                    "cols": [{"id": "col-3", "name": "city", "type": "str"}],
                                    "nested_nodes": [
                                        {
                                            "id": "nested-2",
                                            "name": "geo",
                                            "cols": [],
                                            "nested_nodes": [],
                                            "cardinality": "1 ... 1",
                                        }
                                    ],
                                    "cardinality": "1 ... N",
                                }
                            ],
                        },
                    ],
                    "edges": [
                        {
                            "id": "edge-1",
                            "source": "node-orders",
                            "target": "node-customers",
                            "cardinality": "1 ... N",
                        }
                    ],
                }
            ],
        },
        {
            "description": "project v2.0",
            "submodels": [{"nodes": [], "edges": []}],
        },
    ],
    "queries": [
        {
            "full_query": "db.orders.aggregate([{ $lookup: { from: 'customers' } }])",
            "collections": ["orders", "customers"],
            "highlighted_words": ["$lookup"],
        }
    ],
    "created_at": CREATED_AT,
    "updated_at": UPDATED_AT,
}


@pytest.mark.unit
class TestTemplateMapperToEntity:
    """Reading a template rebuilds the whole typed object graph."""

    def test_reads_the_template_fields(self):
        entity = TemplateMapper.to_entity(RAW_TEMPLATE)

        assert isinstance(entity, TemplateEntity)
        assert entity.slug == "ecommerce"
        assert entity.name == "E-commerce simple"
        assert entity.description == "Productos, clientes, pedidos y pagos"
        assert entity.order == 1
        assert entity.is_active is True
        assert entity.created_at == CREATED_AT
        assert entity.updated_at == UPDATED_AT

    def test_builds_typed_versions_queries_and_graph(self):
        entity = TemplateMapper.to_entity(RAW_TEMPLATE)

        first, second = entity.versions
        assert isinstance(first, TemplateVersion)
        assert first.description == "project v1.0"
        assert second.description == "project v2.0"
        assert second.submodels[0].nodes == []

        submodel = first.submodels[0]
        assert isinstance(submodel, Submodel)

        customers, orders = submodel.nodes
        assert isinstance(customers, Node)
        assert isinstance(customers.position, Position)
        assert (customers.position.x, customers.position.y) == (10.0, 20.0)
        assert isinstance(customers.cols[0], Column)
        assert (customers.cols[0].id, customers.cols[0].name, customers.cols[0].type) == (
            "col-1",
            "id",
            "int",
        )

        nested = orders.nested_nodes[0]
        assert isinstance(nested, NestedNode)
        assert nested.cardinality == "1 ... N"
        assert isinstance(nested.cols[0], Column)
        assert isinstance(nested.nested_nodes[0], NestedNode)
        assert nested.nested_nodes[0].id == "nested-2"
        assert nested.nested_nodes[0].nested_nodes == []

        edge = submodel.edges[0]
        assert isinstance(edge, Edge)
        assert (edge.id, edge.source, edge.target) == ("edge-1", "node-orders", "node-customers")
        assert edge.cardinality == "1 ... N"

        assert isinstance(entity.queries[0], TemplateQuery)
        assert entity.queries[0].collections == ["orders", "customers"]
        assert entity.queries[0].highlighted_words == ["$lookup"]

    def test_applies_defaults_for_optional_fields(self):
        """A minimal document still maps: no order, no is_active, no queries, no timestamps."""
        entity = TemplateMapper.to_entity(
            {
                "slug": "blog-cms",
                "name": "Blog CMS",
                "description": "Posts, autores y comentarios",
                "versions": [{"description": "project v1.0", "submodels": []}],
            }
        )

        assert entity.order == 0
        assert entity.is_active is True
        assert entity.queries == []
        assert entity.created_at is None
        assert entity.updated_at is None

    def test_round_trip_preserves_the_stored_document(self):
        persisted = TemplateMapper.to_persistence(TemplateMapper.to_entity(RAW_TEMPLATE))

        assert persisted == RAW_TEMPLATE


@pytest.mark.unit
class TestTemplateMapperFromDict:
    """``from_dict`` is the seed entry point: JSON is validated by the domain model."""

    def test_builds_a_validated_typed_entity(self):
        entity = TemplateMapper.from_dict(RAW_TEMPLATE)

        assert isinstance(entity, TemplateEntity)
        assert entity.slug == "ecommerce"
        assert isinstance(entity.versions[0], TemplateVersion)
        assert isinstance(entity.versions[0].submodels[0], Submodel)
        assert isinstance(entity.versions[0].submodels[0].nodes[0], Node)
        assert isinstance(entity.queries[0], TemplateQuery)

    def test_ignores_storage_timestamps(self):
        """A seed file is not persisted yet: timestamps stay repository-owned."""
        entity = TemplateMapper.from_dict(RAW_TEMPLATE)

        assert entity.created_at is None
        assert entity.updated_at is None

    def test_persistence_after_from_dict_keeps_the_seed_content(self):
        entity = TemplateMapper.from_dict(RAW_TEMPLATE)

        persisted = TemplateMapper.to_persistence(entity)

        assert persisted["versions"] == RAW_TEMPLATE["versions"]
        assert persisted["queries"] == RAW_TEMPLATE["queries"]

    @pytest.mark.parametrize("slug", ["Ecommerce", "ecommerce_store", ""])
    def test_rejects_an_invalid_slug(self, slug):
        with pytest.raises(ValueError, match="Slug"):
            TemplateMapper.from_dict({**RAW_TEMPLATE, "slug": slug})

    def test_rejects_an_invalid_version_description(self):
        broken = {
            **RAW_TEMPLATE,
            "versions": [{"description": "v1.0", "submodels": []}],
        }

        with pytest.raises(ValueError, match=r"<base> vX\.Y"):
            TemplateMapper.from_dict(broken)

    def test_rejects_a_template_without_versions(self):
        with pytest.raises(ValueError, match="At least one version is required"):
            TemplateMapper.from_dict({**RAW_TEMPLATE, "versions": []})


@pytest.mark.unit
class TestTemplateMapperVersionCompatibility:
    """A cloned template version must be readable as a real version document (S4)."""

    def test_a_template_version_is_readable_by_the_version_mapper(self):
        persisted = TemplateMapper.to_persistence(TemplateMapper.from_dict(RAW_TEMPLATE))

        version = VersionMapper.to_entity(
            {
                "_id": ObjectId(),
                "solution_id": str(ObjectId()),
                **persisted["versions"][0],
            }
        )

        assert version.description == "project v1.0"
        assert isinstance(version.submodels[0], Submodel)
        assert isinstance(version.submodels[0].nodes[0], Node)
        assert version.submodels[0].nodes[0].id == "node-customers"
        assert version.submodels[0].nodes[1].nested_nodes[0].nested_nodes[0].id == "nested-2"
        assert version.submodels[0].edges[0].cardinality == "1 ... N"


@pytest.mark.unit
class TestTemplateMapperToSummary:
    """The aggregation row becomes the domain listing read model."""

    def test_builds_the_summary(self):
        summary = TemplateMapper.to_summary(
            {
                "slug": "ecommerce",
                "name": "E-commerce simple",
                "description": "Productos, clientes, pedidos y pagos",
                "versions_count": 2,
                "queries_count": 6,
            }
        )

        assert summary == TemplateSummary(
            slug="ecommerce",
            name="E-commerce simple",
            description="Productos, clientes, pedidos y pagos",
            versions_count=2,
            queries_count=6,
        )
