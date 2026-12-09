"""Mapper tests for the ``templates`` collection (S1 + S11).

``TemplateMapper`` owns the whole Template graph, exactly like ``VersionMapper``
owns the version graph: a stored/JSON dict must become real dataclasses
(``TemplateVersion`` → ``Submodel`` → ``Node`` → ``Position``/``Column`` →
``NestedNode`` and ``Edge``), and writing it back must not change the stored
shape. Each version keeps its ``purpose`` and the ``preview`` the seed computed
for it. ``from_dict`` is the seed entry point: the same JSON a maintainer edits
must be validated by the domain model before anything is written.
"""
import copy
from datetime import UTC, datetime

import pytest
from bson import ObjectId

from domain.entities.SolutionPreview import SolutionPreview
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

# What the seed stores for a version, once it has built the preview (S13).
STORED_PREVIEW = {
    "nodes": [
        {"id": "node-customers", "x": 10.0, "y": 20.0, "submodel": 0, "cols": 1, "nested_rows": 0},
        {"id": "node-orders", "x": 200.0, "y": 20.0, "submodel": 0, "cols": 1, "nested_rows": 3},
    ],
    "edges": [{"source": "node-orders", "target": "node-customers"}],
    "total_nodes": 2,
}

# A stored template document / seed JSON as loaded from MongoDB or a file. A
# document written before S11 has no ``purpose``; ``preview`` is ``None`` until
# the seed computes it (it is never hand-written).
RAW_TEMPLATE = {
    "slug": "ecommerce",
    "name": "E-commerce simple",
    "description": "Productos, clientes, pedidos y pagos",
    "order": 1,
    "is_active": True,
    "versions": [
        {
            "description": "project v1.0",
            "purpose": "Normalizada: referencias entre colecciones",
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
            "preview": None,
        },
        {
            "description": "project v2.0",
            "purpose": "Desnormalizada: documentos embebidos",
            "submodels": [{"nodes": [], "edges": []}],
            "preview": None,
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
class TestTemplateMapperPurposeAndPreview:
    """S11: the purpose travels with the version and so does its stored preview."""

    def test_reads_the_purpose_and_the_stored_preview(self):
        raw = copy.deepcopy(RAW_TEMPLATE)
        raw["versions"][0]["preview"] = STORED_PREVIEW

        entity = TemplateMapper.to_entity(raw)

        assert [version.purpose for version in entity.versions] == [
            "Normalizada: referencias entre colecciones",
            "Desnormalizada: documentos embebidos",
        ]
        assert entity.versions[0].preview == SolutionPreview.from_dict(STORED_PREVIEW)
        assert entity.versions[1].preview is None

    def test_reads_a_document_stored_before_the_purpose_existed(self):
        """Older documents keep reading until the seed runs again."""
        raw = copy.deepcopy(RAW_TEMPLATE)
        for version in raw["versions"]:
            del version["purpose"]
            del version["preview"]

        entity = TemplateMapper.to_entity(raw)

        assert [version.purpose for version in entity.versions] == ["", ""]
        assert [version.preview for version in entity.versions] == [None, None]

    @pytest.mark.parametrize("raw_preview", ["oops", {}, {"nodes": []}, 5])
    def test_a_malformed_stored_preview_reads_as_none(self, raw_preview):
        raw = copy.deepcopy(RAW_TEMPLATE)
        raw["versions"][0]["preview"] = raw_preview

        assert TemplateMapper.to_entity(raw).versions[0].preview is None

    def test_writes_the_purpose_and_the_preview(self):
        raw = copy.deepcopy(RAW_TEMPLATE)
        raw["versions"][0]["preview"] = STORED_PREVIEW

        persisted = TemplateMapper.to_persistence(TemplateMapper.to_entity(raw))

        assert [version["purpose"] for version in persisted["versions"]] == [
            "Normalizada: referencias entre colecciones",
            "Desnormalizada: documentos embebidos",
        ]
        assert persisted["versions"][0]["preview"] == STORED_PREVIEW
        assert persisted["versions"][1]["preview"] is None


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

    def test_ignores_a_hand_written_preview(self):
        """S13: the seed computes the preview, so a ``preview`` key is not input."""
        raw = copy.deepcopy(RAW_TEMPLATE)
        raw["versions"][0]["preview"] = {"nodes": [], "edges": [], "total_nodes": 99}

        assert TemplateMapper.from_dict(raw).versions[0].preview is None

    def test_reads_the_purpose_of_every_version(self):
        entity = TemplateMapper.from_dict(RAW_TEMPLATE)

        assert [version.purpose for version in entity.versions] == [
            "Normalizada: referencias entre colecciones",
            "Desnormalizada: documentos embebidos",
        ]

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
            "versions": [{"description": "v1.0", "purpose": "Normalizada", "submodels": []}],
        }

        with pytest.raises(ValueError, match=r"<base> vX\.Y"):
            TemplateMapper.from_dict(broken)

    def test_rejects_a_template_without_versions(self):
        with pytest.raises(ValueError, match="At least one version is required"):
            TemplateMapper.from_dict({**RAW_TEMPLATE, "versions": []})


@pytest.mark.unit
class TestTemplateMapperFromDictMalformedSeed:
    """A seed file is authored by hand: every break must fail with a clear path.

    ``KeyError``/``TypeError`` escaping the graph codec are useless to whoever
    fixes the JSON, so ``from_dict`` validates the raw structure first and
    raises ``ValueError`` naming the missing field and where it lives.
    """

    def _message(self, raw) -> str:
        with pytest.raises(ValueError) as excinfo:
            TemplateMapper.from_dict(raw)
        return str(excinfo.value)

    def test_rejects_a_json_that_is_not_an_object(self):
        assert "must be a JSON object" in self._message([RAW_TEMPLATE])

    def test_missing_top_level_field_names_it(self):
        raw = {key: value for key, value in RAW_TEMPLATE.items() if key != "description"}

        message = self._message(raw)

        assert "template" in message
        assert "missing required field 'description'" in message

    def test_missing_version_description_names_its_path(self):
        raw = copy.deepcopy(RAW_TEMPLATE)
        del raw["versions"][1]["description"]

        assert "versions[1]: missing required field 'description'" in self._message(raw)

    @pytest.mark.parametrize("version_index", [0, 1])
    def test_missing_version_purpose_names_its_path(self, version_index):
        raw = copy.deepcopy(RAW_TEMPLATE)
        del raw["versions"][version_index]["purpose"]

        assert f"versions[{version_index}]: missing required field 'purpose'" in self._message(raw)

    @pytest.mark.parametrize("purpose", ["", "   ", "\n\t "])
    def test_empty_version_purpose_names_its_path(self, purpose):
        raw = copy.deepcopy(RAW_TEMPLATE)
        raw["versions"][1]["purpose"] = purpose

        assert "versions[1]: 'purpose' must not be empty" in self._message(raw)

    def test_non_string_version_purpose_names_its_path(self):
        raw = copy.deepcopy(RAW_TEMPLATE)
        raw["versions"][0]["purpose"] = 5

        assert "versions[0]: 'purpose' must be a string" in self._message(raw)

    def test_version_without_submodels_still_maps(self):
        raw = copy.deepcopy(RAW_TEMPLATE)
        raw["versions"] = [{"description": "project v1.0", "purpose": "Normalizada"}]

        assert TemplateMapper.from_dict(raw).versions[0].submodels == []

    @pytest.mark.parametrize("field", ["id", "name", "type"])
    def test_node_missing_a_field_names_its_path(self, field):
        raw = copy.deepcopy(RAW_TEMPLATE)
        del raw["versions"][0]["submodels"][0]["nodes"][1][field]

        message = self._message(raw)

        assert "versions[0].submodels[0].nodes[1]" in message
        assert f"missing required field '{field}'" in message

    def test_node_without_a_position_names_its_path(self):
        raw = copy.deepcopy(RAW_TEMPLATE)
        del raw["versions"][0]["submodels"][0]["nodes"][0]["position"]

        assert (
            "versions[0].submodels[0].nodes[0].position: must be an object with x and y"
            in self._message(raw)
        )

    def test_position_without_a_coordinate_names_its_path(self):
        raw = copy.deepcopy(RAW_TEMPLATE)
        del raw["versions"][0]["submodels"][0]["nodes"][0]["position"]["y"]

        assert (
            "versions[0].submodels[0].nodes[0].position.y: must be a number"
            in self._message(raw)
        )

    def test_column_missing_a_field_names_its_path(self):
        raw = copy.deepcopy(RAW_TEMPLATE)
        del raw["versions"][0]["submodels"][0]["nodes"][0]["cols"][0]["type"]

        message = self._message(raw)

        assert "versions[0].submodels[0].nodes[0].cols[0]" in message
        assert "missing required field 'type'" in message

    def test_nested_node_missing_a_field_names_its_path(self):
        raw = copy.deepcopy(RAW_TEMPLATE)
        del raw["versions"][0]["submodels"][0]["nodes"][1]["nested_nodes"][0]["id"]

        message = self._message(raw)

        assert "versions[0].submodels[0].nodes[1].nested_nodes[0]" in message
        assert "missing required field 'id'" in message

    def test_edge_missing_a_target_names_its_path(self):
        raw = copy.deepcopy(RAW_TEMPLATE)
        del raw["versions"][0]["submodels"][0]["edges"][0]["target"]

        message = self._message(raw)

        assert "versions[0].submodels[0].edges[0]" in message
        assert "missing required field 'target'" in message

    def test_query_missing_full_query_names_its_path(self):
        raw = copy.deepcopy(RAW_TEMPLATE)
        del raw["queries"][0]["full_query"]

        assert "queries[0]: missing required field 'full_query'" in self._message(raw)

    def test_query_collections_must_be_a_list(self):
        raw = copy.deepcopy(RAW_TEMPLATE)
        raw["queries"][0]["collections"] = "orders"

        assert "queries[0].collections: must be a list" in self._message(raw)

    def test_nodes_must_be_a_list(self):
        raw = copy.deepcopy(RAW_TEMPLATE)
        raw["versions"][0]["submodels"][0]["nodes"] = {"id": "node-1"}

        assert (
            "versions[0].submodels[0].nodes: must be a list"
            in self._message(raw)
        )

    @pytest.mark.parametrize(
        ("field", "value", "message"),
        [
            ("order", "1", "order: must be an integer"),
            ("order", True, "order: must be an integer"),
            ("is_active", "true", "is_active: must be true or false"),
        ],
    )
    def test_rejects_wrongly_typed_metadata(self, field, value, message):
        assert message in self._message({**RAW_TEMPLATE, field: value})

    @pytest.mark.parametrize("field", ["slug", "name", "description"])
    def test_rejects_a_non_string_scalar_field(self, field):
        assert f"template: '{field}' must be a string" in self._message(
            {**RAW_TEMPLATE, field: 5}
        )

    def test_rejects_a_non_string_node_field(self):
        raw = copy.deepcopy(RAW_TEMPLATE)
        raw["versions"][0]["submodels"][0]["nodes"][0]["id"] = 5

        message = self._message(raw)

        assert "versions[0].submodels[0].nodes[0]" in message
        assert "'id' must be a string" in message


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
