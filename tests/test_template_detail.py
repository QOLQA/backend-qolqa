"""GET /templates/{slug}: the template detail (S14 + S12).

The contract under test, verbatim from S14:

- Bearer auth like the rest of the API → no token is 401. Templates are a global
  catalogue, so **403 does not apply**: any authenticated user (admin or not)
  reads the same detail;
- the slug is validated with ``^[a-z0-9-]+$`` → 422 with a plain ``{"detail":
  "<string>"}`` body (the domain error, never a Pydantic list). Validation runs
  in the use case, before any repository call, so an invalid slug is a 422 even
  though it is a path parameter;
- ``{ slug, is_active: true }`` → missing or inactive is 404 ``{"detail":
  "Plantilla no encontrada"}``;
- the body is transformed, never echoed: ``versions[].description`` is returned
  as ``versions[].name``, ``purpose`` and ``preview`` are copied, ``tables`` is
  computed with ``build_tables``, ``tables_count`` is the table count of the
  **last** version (the one a new project opens on) and ``queries`` exposes only
  ``full_query`` and ``collections``. ``submodels``, ``_id``, ``highlighted_words``
  and ``solution_id`` are never returned;
- a legacy row without a stored preview (templates seeded before S13) still gets
  one: it is computed with ``build_preview``, the same builder a project uses
  when it saves a version, so the contract never breaks;
- the response is cacheable for a short time: ``Cache-Control: private,
  max-age=300``.

The expected body is derived from the real ``seeds/templates/ecommerce.json``
(parsed with ``TemplateMapper.from_dict`` exactly like the seed does, with the
seed-computed preview), so the test pins the shipped catalogue's rendering and
not a hand-copied fixture. Repository mocks are at the repository level, per the
project testing conventions.

``authenticated_client`` uses ``raise_app_exceptions=False``, so an unexpected
error is observed through the global handler as a 500, exactly like a real
client.
"""
import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import status
from pydantic import ValidationError

from application.dtos.template.queries import GetTemplateDetailQuery
from application.dtos.template.results import (
    TemplateDetailResult,
    TemplateQueryResult,
    TemplateVersionResult,
)
from application.use_cases.template.GetTemplateDetail import get_template_detail
from domain.entities.SolutionPreview import SolutionPreview
from domain.entities.TemplateEntity import TemplateEntity
from domain.errors import TEMPLATE_NOT_FOUND, InvalidTemplateSlug, Missing
from domain.services.template_views import TemplateTable, build_preview, build_tables
from infra.persistence.mappers import TemplateMapper
from infra.presentation.dtos.template.response import TemplateDetail

TEMPLATE_REPO = "infra.persistence.repositories.TemplateRepositoryImpl"

SEEDS_DIR = Path(__file__).resolve().parent.parent / "seeds" / "templates"

# S4/S14: the 422 body is the domain error's message, as a plain string.
INVALID_SLUG_DETAIL = (
    "El formato de la plantilla no es válido (debe cumplir ^[a-z0-9-]+$)"
)

# Short private cache: the catalogue changes only when the seed runs (S14).
EXPECTED_CACHE_CONTROL = "private, max-age=300"

# Keys the detail must never expose, at any depth.
FORBIDDEN_KEYS = {"submodels", "_id", "highlighted_words", "solution_id"}

VERSION_KEYS = ["name", "purpose", "tables", "preview"]
TABLE_KEYS = ["name", "fields_count"]
QUERY_KEYS = ["full_query", "collections"]
PREVIEW_KEYS = ["nodes", "edges", "total_nodes"]
DETAIL_KEYS = [
    "slug",
    "name",
    "description",
    "versions_count",
    "queries_count",
    "tables_count",
    "versions",
    "queries",
]


def load_seed_template(slug: str = "ecommerce") -> TemplateEntity:
    """The template exactly as the seed stores it (S13 preview included)."""
    raw = json.loads((SEEDS_DIR / f"{slug}.json").read_text(encoding="utf-8"))
    template = TemplateMapper.from_dict(raw)
    for version in template.versions:
        version.preview = build_preview(version.submodels)
    return template


def expected_body(template: TemplateEntity) -> dict:
    """The exact S14 body for ``template``, built from the domain read views."""
    versions = [
        {
            "name": version.description,
            "purpose": version.purpose,
            "tables": [
                {"name": table.name, "fields_count": table.fields_count}
                for table in build_tables(version.submodels)
            ],
            "preview": build_preview(version.submodels).to_dict(),
        }
        for version in template.versions
    ]
    return {
        "slug": template.slug,
        "name": template.name,
        "description": template.description,
        "versions_count": len(template.versions),
        "queries_count": len(template.queries),
        "tables_count": len(versions[-1]["tables"]) if versions else 0,
        "versions": versions,
        "queries": [
            {"full_query": query.full_query, "collections": query.collections}
            for query in template.queries
        ],
    }


def a_version(
    name: str = "project v1.0",
    purpose: str = "Normalizada: referencias entre colecciones.",
    tables=(),
) -> TemplateVersionResult:
    """A read-model version for the strictness tests."""
    return TemplateVersionResult(
        name=name, purpose=purpose, tables=list(tables), preview=SolutionPreview()
    )


def all_keys(payload) -> set[str]:
    """Every dict key of a JSON payload, at any depth."""
    keys: set[str] = set()
    if isinstance(payload, dict):
        for key, value in payload.items():
            keys.add(key)
            keys |= all_keys(value)
    elif isinstance(payload, list):
        for item in payload:
            keys |= all_keys(item)
    return keys


def patch_repository(template: TemplateEntity | None):
    """Patch the repository method the use case calls (repository-level mock)."""
    patcher = patch(f"{TEMPLATE_REPO}.get_active_by_slug", new_callable=AsyncMock)
    mocked = patcher.start()
    mocked.return_value = template
    return mocked, patcher


def stub_repository(template: TemplateEntity | None) -> SimpleNamespace:
    return SimpleNamespace(get_active_by_slug=AsyncMock(return_value=template))


@pytest.mark.integration
class TestTemplateDetailEndpoint:
    """S14 over HTTP: exact transformed body, cache header, 422/404/401."""

    @pytest.fixture(scope="class")
    def template(self) -> TemplateEntity:
        return load_seed_template("ecommerce")

    @pytest.mark.asyncio
    async def test_returns_exactly_the_s14_body_for_the_ecommerce_seed(
        self, authenticated_client, template
    ):
        mocked, patcher = patch_repository(template)
        try:
            response = await authenticated_client.get("/templates/ecommerce")
        finally:
            patcher.stop()

        assert response.status_code == status.HTTP_200_OK
        assert response.json() == expected_body(template)
        # The exact key sets the frontend validates.
        assert list(response.json()) == DETAIL_KEYS
        for version in response.json()["versions"]:
            assert list(version) == VERSION_KEYS
            for table in version["tables"]:
                assert list(table) == TABLE_KEYS
            assert list(version["preview"]) == PREVIEW_KEYS
        for query in response.json()["queries"]:
            assert list(query) == QUERY_KEYS
        # The template is looked up by its public slug, active only.
        mocked.assert_awaited_once_with("ecommerce")

    @pytest.mark.asyncio
    async def test_sets_a_short_private_cache_control_header(
        self, authenticated_client, template
    ):
        mocked, patcher = patch_repository(template)
        try:
            response = await authenticated_client.get("/templates/ecommerce")
        finally:
            patcher.stop()
            mocked.assert_awaited_once_with("ecommerce")

        assert response.status_code == status.HTTP_200_OK
        assert response.headers["Cache-Control"] == EXPECTED_CACHE_CONTROL

    @pytest.mark.asyncio
    async def test_version_name_is_the_description_and_purpose_is_copied(
        self, authenticated_client, template
    ):
        _, patcher = patch_repository(template)
        try:
            response = await authenticated_client.get("/templates/ecommerce")
        finally:
            patcher.stop()

        versions = response.json()["versions"]
        assert [version["name"] for version in versions] == [
            version.description for version in template.versions
        ]
        assert [version["purpose"] for version in versions] == [
            version.purpose for version in template.versions
        ]

    @pytest.mark.asyncio
    async def test_tables_match_build_tables_and_tables_count_is_the_last_version(
        self, authenticated_client, template
    ):
        _, patcher = patch_repository(template)
        try:
            response = await authenticated_client.get("/templates/ecommerce")
        finally:
            patcher.stop()

        body = response.json()
        for returned, version in zip(body["versions"], template.versions, strict=True):
            assert returned["tables"] == [
                {"name": table.name, "fields_count": table.fields_count}
                for table in build_tables(version.submodels)
            ]

        last_version = template.versions[-1]
        last_tables = build_tables(last_version.submodels)
        assert body["tables_count"] == len(last_tables) == 2
        # S12/B2: the embedded `orders` table counts its 4 own columns plus its
        # 3 embedded documents.
        orders = next(table for table in last_tables if table.name == "orders")
        assert orders.fields_count == 7
        assert {"name": "orders", "fields_count": 7} in body["versions"][-1]["tables"]

    @pytest.mark.asyncio
    async def test_queries_only_expose_full_query_and_collections(
        self, authenticated_client, template
    ):
        _, patcher = patch_repository(template)
        try:
            response = await authenticated_client.get("/templates/ecommerce")
        finally:
            patcher.stop()

        assert response.json()["queries"] == [
            {"full_query": query.full_query, "collections": query.collections}
            for query in template.queries
        ]

    @pytest.mark.asyncio
    async def test_never_exposes_submodels_id_or_highlighted_words(
        self, authenticated_client, template
    ):
        assert template.queries[0].highlighted_words  # the seed does author them
        _, patcher = patch_repository(template)
        try:
            response = await authenticated_client.get("/templates/ecommerce")
        finally:
            patcher.stop()

        assert response.status_code == status.HTTP_200_OK
        assert not (all_keys(response.json()) & FORBIDDEN_KEYS)
        assert "highlighted_words" not in response.text
        assert "submodels" not in response.text

    @pytest.mark.asyncio
    async def test_a_legacy_row_without_a_stored_preview_gets_the_computed_one(
        self, authenticated_client
    ):
        """Templates seeded before S13 carry no preview; the body still validates."""
        template = load_seed_template("ecommerce")
        for version in template.versions:
            version.preview = None

        _, patcher = patch_repository(template)
        try:
            response = await authenticated_client.get("/templates/ecommerce")
        finally:
            patcher.stop()

        assert response.status_code == status.HTTP_200_OK
        assert response.json() == expected_body(template)
        for returned, version in zip(
            response.json()["versions"], template.versions, strict=True
        ):
            assert returned["preview"] == build_preview(version.submodels).to_dict()

    @pytest.mark.parametrize("slug", ["Ecommerce", "a_b"])
    @pytest.mark.asyncio
    async def test_an_invalid_slug_is_a_422_string_detail_without_a_repository_call(
        self, authenticated_client, slug
    ):
        """S4/S14: the domain error's message, never Pydantic's error list."""
        mocked, patcher = patch_repository(load_seed_template("ecommerce"))
        try:
            response = await authenticated_client.get(f"/templates/{slug}")
        finally:
            patcher.stop()

        assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        body = response.json()
        assert body == {"detail": INVALID_SLUG_DETAIL}
        assert isinstance(body["detail"], str)
        assert mocked.await_count == 0

    @pytest.mark.asyncio
    async def test_a_missing_or_inactive_template_is_a_404_with_the_contract_body(
        self, authenticated_client
    ):
        """The repository filters ``is_active: true``, so both cases answer None."""
        mocked, patcher = patch_repository(None)
        try:
            response = await authenticated_client.get("/templates/ecommerce")
        finally:
            patcher.stop()

        assert response.status_code == status.HTTP_404_NOT_FOUND
        assert response.json() == {"detail": "Plantilla no encontrada"}
        mocked.assert_awaited_once_with("ecommerce")

    def test_requires_authentication(self, client):
        """No token → 401. Templates are global, so 403 does not apply."""
        response = client.get("/templates/ecommerce")

        assert response.status_code == status.HTTP_401_UNAUTHORIZED


@pytest.mark.unit
class TestGetTemplateDetailUseCase:
    """The transformation rules of S14, without HTTP."""

    @pytest.fixture(scope="class")
    def template(self) -> TemplateEntity:
        return load_seed_template("ecommerce")

    @pytest.mark.asyncio
    async def test_returns_the_transformed_read_model(self, template):
        repository = stub_repository(template)

        detail = await get_template_detail(
            repository, GetTemplateDetailQuery(slug="ecommerce")
        )

        repository.get_active_by_slug.assert_awaited_once_with("ecommerce")
        assert detail.slug == template.slug
        assert detail.name == template.name
        assert detail.description == template.description
        assert detail.versions_count == len(template.versions) == 2
        assert detail.queries_count == len(template.queries)
        assert [version.name for version in detail.versions] == [
            version.description for version in template.versions
        ]
        assert [version.purpose for version in detail.versions] == [
            version.purpose for version in template.versions
        ]
        assert [version.tables for version in detail.versions] == [
            build_tables(version.submodels) for version in template.versions
        ]
        assert [version.preview for version in detail.versions] == [
            version.preview for version in template.versions
        ]

    @pytest.mark.asyncio
    async def test_tables_count_is_the_table_count_of_the_last_version(self, template):
        repository = stub_repository(template)

        detail = await get_template_detail(
            repository, GetTemplateDetailQuery(slug="ecommerce")
        )

        assert detail.tables_count == len(build_tables(template.versions[-1].submodels))

    @pytest.mark.asyncio
    async def test_queries_carry_only_full_query_and_collections(self, template):
        repository = stub_repository(template)

        detail = await get_template_detail(
            repository, GetTemplateDetailQuery(slug="ecommerce")
        )

        assert detail.queries == [
            TemplateQueryResult(
                full_query=query.full_query, collections=query.collections
            )
            for query in template.queries
        ]
        for query in detail.queries:
            assert not hasattr(query, "highlighted_words")

    @pytest.mark.asyncio
    async def test_the_stored_preview_is_copied_not_recomputed(self, template):
        """S14: `preview` is copied as-is; only a legacy None falls back."""
        stored = SolutionPreview(total_nodes=42)
        template.versions[0].preview = stored
        repository = stub_repository(template)

        try:
            detail = await get_template_detail(
                repository, GetTemplateDetailQuery(slug="ecommerce")
            )
        finally:
            template.versions[0].preview = build_preview(template.versions[0].submodels)

        assert detail.versions[0].preview is stored

    @pytest.mark.asyncio
    async def test_a_legacy_version_without_preview_falls_back_to_build_preview(
        self, template
    ):
        template.versions[0].preview = None
        repository = stub_repository(template)

        try:
            detail = await get_template_detail(
                repository, GetTemplateDetailQuery(slug="ecommerce")
            )
        finally:
            template.versions[0].preview = build_preview(template.versions[0].submodels)

        expected = build_preview(template.versions[0].submodels)
        assert detail.versions[0].preview == expected
        assert detail.versions[0].preview.to_dict() == expected.to_dict()

    @pytest.mark.asyncio
    async def test_a_template_without_versions_has_a_zero_tables_count(self):
        empty = TemplateEntity(slug="empty", name="Vacía", description="Sin versiones")
        repository = stub_repository(empty)

        detail = await get_template_detail(repository, GetTemplateDetailQuery(slug="empty"))

        assert detail.versions == []
        assert detail.tables_count == 0
        assert detail.versions_count == 0

    @pytest.mark.asyncio
    async def test_an_invalid_slug_raises_before_touching_the_repository(self):
        repository = stub_repository(None)

        with pytest.raises(InvalidTemplateSlug) as error:
            await get_template_detail(
                repository, GetTemplateDetailQuery(slug="a_b")
            )

        assert error.value.msg == INVALID_SLUG_DETAIL
        repository.get_active_by_slug.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_a_missing_or_inactive_template_raises_missing(self):
        repository = stub_repository(None)

        with pytest.raises(Missing) as error:
            await get_template_detail(
                repository, GetTemplateDetailQuery(slug="ecommerce")
            )

        assert error.value.msg == TEMPLATE_NOT_FOUND == "Plantilla no encontrada"
        repository.get_active_by_slug.assert_awaited_once_with("ecommerce")


@pytest.mark.unit
class TestTemplateDetailStrictness:
    """The response DTO owns S14's types: the front rejects one malformed field."""

    @pytest.fixture
    def detail(self) -> TemplateDetailResult:
        return TemplateDetailResult(
            slug="ecommerce",
            name="E-commerce simple",
            description="Productos, clientes, pedidos y pagos",
            versions_count=1,
            queries_count=1,
            tables_count=1,
            versions=[a_version(tables=[TemplateTable(name="orders", fields_count=5)])],
            queries=[
                TemplateQueryResult(
                    full_query="Obtener los pedidos de un cliente.",
                    collections=["orders", "customers"],
                )
            ],
        )

    def test_maps_a_valid_read_model(self, detail):
        response = TemplateDetail.from_detail(detail)

        assert response.model_dump() == {
            "slug": "ecommerce",
            "name": "E-commerce simple",
            "description": "Productos, clientes, pedidos y pagos",
            "versions_count": 1,
            "queries_count": 1,
            "tables_count": 1,
            "versions": [
                {
                    "name": "project v1.0",
                    "purpose": "Normalizada: referencias entre colecciones.",
                    "tables": [{"name": "orders", "fields_count": 5}],
                    "preview": {"nodes": [], "edges": [], "total_nodes": 0},
                }
            ],
            "queries": [
                {
                    "full_query": "Obtener los pedidos de un cliente.",
                    "collections": ["orders", "customers"],
                }
            ],
        }

    @pytest.mark.parametrize(
        "malformed",
        [
            pytest.param(("slug", ""), id="empty-slug"),
            pytest.param(("name", ""), id="empty-name"),
            pytest.param(("description", ""), id="empty-description"),
            pytest.param(("versions_count", -1), id="negative-versions-count"),
            pytest.param(("queries_count", -1), id="negative-queries-count"),
            pytest.param(("tables_count", -1), id="negative-tables-count"),
            pytest.param(("versions", [a_version(name="")]), id="empty-version-name"),
            pytest.param(("versions", [a_version(purpose="")]), id="empty-purpose"),
            pytest.param(
                ("versions", [a_version(tables=[TemplateTable(name="", fields_count=1)])]),
                id="empty-table-name",
            ),
            pytest.param(
                (
                    "versions",
                    [a_version(tables=[TemplateTable(name="orders", fields_count=-1)])],
                ),
                id="negative-fields-count",
            ),
            pytest.param(
                ("queries", [TemplateQueryResult(full_query="", collections=["orders"])]),
                id="empty-full-query",
            ),
            pytest.param(
                ("queries", [TemplateQueryResult(full_query="x", collections=[""])]),
                id="empty-collection-name",
            ),
        ],
    )
    def test_rejects_a_malformed_read_model(self, detail, malformed):
        field, value = malformed
        with pytest.raises(ValidationError):
            TemplateDetail.from_detail(replace(detail, **{field: value}))
