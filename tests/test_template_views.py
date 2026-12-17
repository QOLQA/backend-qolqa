"""Domain read views of a template version (S12).

The template detail shows, per version, its tables and its thumbnail. Both are
pure transformations over the version's submodels:

- ``build_tables`` lists one ``TemplateTable`` per top-level node, with the
  number of fields the front draws: the node's own columns plus one per document
  it embeds (its direct ``nested_nodes``);
- ``build_preview`` delegates to ``SolutionPreview.from_submodels`` — the same
  function that builds a project's thumbnail when the version is saved — so the
  stored preview of a template version and the one of a project created from it
  are identical by construction, not by keeping two implementations in sync.

The tests cover the transformations plus the shipped ecommerce template, where
the v2.0 ``orders`` table must count exactly its own columns and the documents it
embeds.
"""
import json
from pathlib import Path

import pytest

from domain.entities.SolutionEntity import SolutionEntity
from domain.entities.SolutionPreview import SolutionPreview
from domain.entities.VersionEntity import (
    Column,
    Edge,
    NestedNode,
    Node,
    Position,
    Submodel,
    VersionEntity,
)
from domain.services.template_views import TemplateTable, build_preview, build_tables

SEEDS_DIR = Path(__file__).resolve().parent.parent / 'seeds' / 'templates'


def column(name: str, owner: str = "table") -> Column:
    return Column(id=f"{owner}-{name}", name=name, type="string")


def nested_node(name: str, cols: tuple[str, ...] = ("id",), nested=()) -> NestedNode:
    return NestedNode(
        id=name,
        name=name,
        cols=[column(col, name) for col in cols],
        nested_nodes=list(nested),
    )


def table_node(name: str, cols: tuple[str, ...] = ("id",), nested=()) -> Node:
    return Node(
        id=name,
        name=name,
        type="entity",
        position=Position(x=0.0, y=0.0),
        cols=[column(col, name) for col in cols],
        nested_nodes=list(nested),
    )


def raw_node(name: str, cols: int, nested: int) -> dict:
    """The shape Mongo returns: plain dicts instead of typed dataclasses."""
    return {
        "id": name,
        "name": name,
        "type": "entity",
        "position": {"x": 0, "y": 0},
        "cols": [{"id": f"{name}-c{i}", "name": f"c{i}", "type": "string"} for i in range(cols)],
        "nested_nodes": [
            {
                "id": f"{name}-embedded-{i}",
                "name": f"embedded_{i}",
                "cols": [{"id": f"{name}-embedded-{i}-x", "name": "x", "type": "string"}],
                "nested_nodes": [],
            }
            for i in range(nested)
        ],
    }


@pytest.mark.unit
class TestBuildTables:
    """One table per top-level node, in submodel then node order."""

    def test_lists_one_table_per_top_level_node_in_submodel_then_node_order(self):
        submodels = [
            Submodel(nodes=[table_node("customers", ("id", "email")), table_node("orders")]),
            Submodel(nodes=[table_node("payments")]),
        ]

        assert build_tables(submodels) == [
            TemplateTable(name="customers", fields_count=2),
            TemplateTable(name="orders", fields_count=1),
            TemplateTable(name="payments", fields_count=1),
        ]

    def test_fields_count_adds_one_per_direct_embedded_document(self):
        embedded_with_child = nested_node(
            "items",
            ("sku", "quantity"),
            nested=[nested_node("discount", ("code",))],
        )
        submodels = [
            Submodel(
                nodes=[
                    table_node(
                        "orders",
                        ("id", "status"),
                        nested=[embedded_with_child, nested_node("payment")],
                    )
                ]
            )
        ]

        assert build_tables(submodels) == [TemplateTable(name="orders", fields_count=4)]

    def test_ignores_the_columns_inside_embedded_documents(self):
        """A nested document contributes one field, never its own columns."""
        shipping = nested_node("shipping", ("city", "zip"), nested=[nested_node("geo", ("lat", "lng"))])
        submodels = [Submodel(nodes=[table_node("customers", ("id",), nested=[shipping])])]

        assert build_tables(submodels)[0].fields_count == 2

    def test_accepts_plain_dict_submodels_from_the_database(self):
        submodels = [{"nodes": [raw_node("orders", 3, 2), raw_node("customers", 4, 0)], "edges": []}]

        assert build_tables(submodels) == [
            TemplateTable(name="orders", fields_count=5),
            TemplateTable(name="customers", fields_count=4),
        ]

    @pytest.mark.parametrize("submodels", [[], None])
    def test_no_submodels_gives_no_tables(self, submodels):
        assert build_tables(submodels) == []


@pytest.mark.unit
class TestBuildPreview:
    """The preview is the project thumbnail builder, not a second implementation."""

    def test_returns_the_solution_preview_of_the_submodels(self):
        submodels = [
            Submodel(
                nodes=[table_node("orders", ("id", "status"), nested=[nested_node("items")])],
                edges=[Edge(id="self", source="orders", target="orders")],
            )
        ]

        preview = build_preview(submodels)

        assert isinstance(preview, SolutionPreview)
        assert preview == SolutionPreview.from_submodels(submodels)
        assert [node.id for node in preview.nodes] == ["orders"]
        # The shared builder owns the rules: a self-loop is not a relationship.
        assert preview.edges == []
        assert preview.total_nodes == 1

    def test_an_empty_version_has_the_empty_preview(self):
        assert build_preview([]) == SolutionPreview.from_submodels([])


@pytest.mark.unit
class TestEcommerceVersionViews:
    """Concrete numbers from the shipped ecommerce template (S12)."""

    @pytest.fixture(scope="class")
    def versions(self):
        from infra.persistence.mappers import TemplateMapper

        raw = json.loads((SEEDS_DIR / "ecommerce.json").read_text(encoding="utf-8"))
        return TemplateMapper.from_dict(raw).versions

    def test_v2_orders_counts_its_own_columns_plus_its_direct_embedded_documents(self, versions):
        orders = next(
            node
            for submodel in versions[1].submodels
            for node in submodel.nodes
            if node.name == "orders"
        )

        assert len(orders.cols) == 4
        assert [nested.name for nested in orders.nested_nodes] == ["items", "customer", "payment"]
        # 4 own columns + 3 embedded documents. The columns inside those
        # documents belong to them, so they never reach the table count.
        assert build_tables(versions[1].submodels) == [
            TemplateTable(name="orders", fields_count=7),
            TemplateTable(name="customers", fields_count=5),
        ]

    def test_v1_tables_are_the_normalized_collections(self, versions):
        assert build_tables(versions[0].submodels) == [
            TemplateTable(name="customers", fields_count=5),
            TemplateTable(name="orders", fields_count=5),
            TemplateTable(name="payments", fields_count=6),
            TemplateTable(name="products", fields_count=6),
            TemplateTable(name="order_items", fields_count=6),
        ]

    def test_the_preview_equals_the_one_a_project_stores_when_saving_that_version(self, versions):
        template_version = versions[1]
        solution = SolutionEntity.create(id="sol-1", name="Mi tienda", user_id="user-1")
        version = VersionEntity(
            id="ver-1",
            submodels=template_version.submodels,
            description=template_version.description,
            solution_id=solution.id,
        )

        # The path RecordSavedVersion takes when a version is saved in a project.
        solution.record_saved_version(version)

        assert solution.preview == build_preview(template_version.submodels)
        assert solution.preview.to_dict() == build_preview(template_version.submodels).to_dict()
        assert solution.preview.total_nodes == 2
