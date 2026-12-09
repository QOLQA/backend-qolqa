"""Domain rules for the Template entity (S1 + S11).

A template is a curated pair of contrasting versions plus their queries. The
slug is the public identifier (``^[a-z0-9-]+$``), every version description must
follow the ``<base> vX.Y`` format the frontend parses to number new versions,
every version carries the sentence that explains what is different about it,
and every query reuses the QueryEntity limits.

These tests exercise the entity through its public factory: every invalid input
must raise ``ValueError`` with a clear message and no partially-built entity.
"""
import pytest

from domain.entities.SolutionPreview import SolutionPreview
from domain.entities.TemplateEntity import (
    TemplateEntity,
    TemplateQuery,
    TemplateSummary,
    TemplateVersion,
)
from domain.entities.VersionEntity import Edge, Node, Position, Submodel


def submodel() -> Submodel:
    return Submodel(
        nodes=[
            Node(
                id="node-orders",
                name="orders",
                type="entity",
                position=Position(x=10.0, y=20.0),
                cols=[],
            )
        ],
        edges=[Edge(id="edge-1", source="node-orders", target="node-orders")],
    )


def version(
    description: str = "project v1.0",
    purpose: str = "Normalizada: referencias entre colecciones",
) -> TemplateVersion:
    return TemplateVersion(description=description, purpose=purpose, submodels=[submodel()])


def query(full_query: str = "db.orders.find({})") -> TemplateQuery:
    return TemplateQuery(
        full_query=full_query,
        collections=["orders"],
        highlighted_words=["orders"],
    )


def create(**overrides) -> TemplateEntity:
    kwargs = {
        "slug": "ecommerce",
        "name": "E-commerce simple",
        "description": "Productos, clientes, pedidos y pagos",
        "versions": [version("project v1.0"), version("project v2.0")],
        "queries": [query()],
        "order": 1,
    }
    kwargs.update(overrides)
    return TemplateEntity.create(**kwargs)


@pytest.mark.unit
class TestTemplateEntityCreate:
    """``create`` builds a valid template or fails with a clear message."""

    def test_builds_the_template_with_every_spec_field(self):
        entity = create()

        assert entity.slug == "ecommerce"
        assert entity.name == "E-commerce simple"
        assert entity.description == "Productos, clientes, pedidos y pagos"
        assert entity.order == 1
        assert entity.is_active is True
        assert [v.description for v in entity.versions] == ["project v1.0", "project v2.0"]
        assert [v.purpose for v in entity.versions] == [
            "Normalizada: referencias entre colecciones",
            "Normalizada: referencias entre colecciones",
        ]
        assert entity.versions[0].submodels[0].nodes[0].id == "node-orders"
        assert entity.queries[0].full_query == "db.orders.find({})"
        assert entity.queries[0].collections == ["orders"]
        assert entity.queries[0].highlighted_words == ["orders"]

    def test_new_template_has_no_persistence_timestamps(self):
        """Timestamps belong to the repository: created_at is set only on insert."""
        entity = create()

        assert entity.created_at is None
        assert entity.updated_at is None

    def test_strips_surrounding_whitespace(self):
        entity = create(
            slug="  ecommerce  ",
            name="  E-commerce simple  ",
            description="  Productos, clientes  ",
        )

        assert entity.slug == "ecommerce"
        assert entity.name == "E-commerce simple"
        assert entity.description == "Productos, clientes"

    def test_stores_stripped_version_descriptions_purposes_and_queries(self):
        """Validation uses the stripped copy, so that is what gets stored too."""
        entity = create(
            versions=[version("  project v1.0  ", "  Normalizada: referencias entre colecciones  ")],
            queries=[query("  db.orders.find({})  ")],
        )

        assert entity.versions[0].description == "project v1.0"
        assert entity.versions[0].purpose == "Normalizada: referencias entre colecciones"
        assert entity.queries[0].full_query == "db.orders.find({})"

    def test_a_version_has_no_preview_until_the_seed_builds_it(self):
        assert create().versions[0].preview is None

    def test_keeps_the_preview_a_stored_version_already_carries(self):
        preview = SolutionPreview.from_submodels([submodel()])
        entity = create(
            versions=[
                TemplateVersion(
                    description="project v1.0",
                    purpose="Normalizada: referencias entre colecciones",
                    submodels=[submodel()],
                    preview=preview,
                )
            ]
        )

        assert entity.versions[0].preview == preview

    def test_defaults_order_is_active_and_queries(self):
        entity = TemplateEntity.create(
            slug="blog-cms",
            name="Blog CMS",
            description="Posts, autores y comentarios",
            versions=[version("project v1.0")],
        )

        assert entity.order == 0
        assert entity.is_active is True
        assert entity.queries == []

    @pytest.mark.parametrize("slug", ["ecommerce", "travel-agency", "blog-cms", "restaurant", "a", "v1-0"])
    def test_accepts_slugs_matching_the_public_format(self, slug):
        assert create(slug=slug).slug == slug

    @pytest.mark.parametrize(
        ("slug", "message"),
        [
            ("", "Slug is required"),
            ("   ", "Slug is required"),
            ("Ecommerce", r"Slug must match the format \^\[a-z0-9-\]\+\$"),
            ("ecommerce_store", r"Slug must match the format"),
            ("e commerce", r"Slug must match the format"),
            ("ecommerce!", r"Slug must match the format"),
            ("ñandú", r"Slug must match the format"),
        ],
    )
    def test_rejects_slugs_outside_the_public_format(self, slug, message):
        with pytest.raises(ValueError, match=message):
            create(slug=slug)

    @pytest.mark.parametrize("name", ["", "   "])
    def test_rejects_an_empty_name(self, name):
        with pytest.raises(ValueError, match="Template name cannot be empty"):
            create(name=name)

    @pytest.mark.parametrize("description", ["", "   "])
    def test_rejects_an_empty_description(self, description):
        with pytest.raises(ValueError, match="Template description cannot be empty"):
            create(description=description)

    @pytest.mark.parametrize("versions", [[], None])
    def test_rejects_a_template_without_versions(self, versions):
        with pytest.raises(ValueError, match="At least one version is required"):
            create(versions=versions)

    @pytest.mark.parametrize(
        ("description", "message"),
        [
            ("", r"Version description must follow the '<base> vX\.Y' format"),
            ("   ", r"Version description must follow the '<base> vX\.Y' format"),
            ("v1.0", r"Version description must follow the '<base> vX\.Y' format"),
            ("project 1.0", r"Version description must follow the '<base> vX\.Y' format"),
            ("project v1", r"Version description must follow the '<base> vX\.Y' format"),
            ("project v1.0 extra", r"Version description must follow the '<base> vX\.Y' format"),
            ("project v1.0.2", r"Version description must follow the '<base> vX\.Y' format"),
        ],
    )
    def test_rejects_version_descriptions_outside_the_base_vX_Y_format(self, description, message):
        with pytest.raises(ValueError, match=message):
            create(versions=[TemplateVersion(description=description, purpose="Normalizada")])

    @pytest.mark.parametrize("description", ["project v1.0", "project v2.10", "travel agency v1.0", "Project v1.0"])
    def test_accepts_version_descriptions_matching_the_base_vX_Y_format(self, description):
        entity = create(versions=[TemplateVersion(description=description, purpose="Normalizada")])

        assert entity.versions[0].description == description

    @pytest.mark.parametrize("purpose", ["", "   ", "\n\t"])
    def test_rejects_an_empty_version_purpose(self, purpose):
        with pytest.raises(ValueError, match="Version purpose cannot be empty"):
            create(versions=[TemplateVersion(description="project v1.0", purpose=purpose)])

    @pytest.mark.parametrize("full_query", ["", "   "])
    def test_rejects_an_empty_full_query(self, full_query):
        with pytest.raises(ValueError, match="full_query cannot be empty"):
            create(queries=[TemplateQuery(full_query=full_query)])

    def test_accepts_a_full_query_of_the_maximum_length(self):
        entity = create(queries=[query("a" * 10000)])

        assert len(entity.queries[0].full_query) == 10000

    def test_rejects_a_full_query_above_the_maximum_length(self):
        with pytest.raises(ValueError, match="full_query cannot exceed 10000 characters"):
            create(queries=[query("a" * 10001)])


@pytest.mark.unit
class TestTemplateVersion:
    """A version is authored with its purpose; the preview is never hand-written."""

    def test_purpose_is_required(self):
        with pytest.raises(TypeError):
            TemplateVersion(description="project v1.0")

    def test_preview_defaults_to_none(self):
        version_object = TemplateVersion(
            description="project v1.0",
            purpose="Normalizada: referencias entre colecciones",
        )

        assert version_object.preview is None
        assert version_object.submodels == []


@pytest.mark.unit
class TestTemplateSummary:
    """The listing read model lives in the domain so the port stays free of DTOs."""

    def test_holds_the_listing_counts(self):
        summary = TemplateSummary(
            slug="ecommerce",
            name="E-commerce simple",
            description="Productos, clientes, pedidos y pagos",
            versions_count=2,
            queries_count=6,
        )

        assert (summary.slug, summary.name, summary.description) == (
            "ecommerce",
            "E-commerce simple",
            "Productos, clientes, pedidos y pagos",
        )
        assert summary.versions_count == 2
        assert summary.queries_count == 6
