"""GET /templates: the project template listing (S3 + S6.1).

Templates are a global catalogue: every authenticated user may list them, so
there is no ownership guard and **403 does not apply** — the only auth failure
is the missing/invalid token → 401.

Filtering (``is_active: true``) and ordering (``order`` ascending) happen in the
repository aggregation (pinned in ``test_template_repo.py``); the endpoint tests
mock ``list_active_summaries`` at the repository level and pin the exact payload
the frontend validates: only the five contracted keys, never ``_id``,
``versions`` or ``queries``. A summary that breaks the strict types (S3) must
never be silently serialized: the whole response fails instead, because the
frontend treats any malformed row as a broken body.

``authenticated_client`` uses ``raise_app_exceptions=False``, so an unexpected
error is observed through the global handler as a 500, exactly like a real
client.
"""
from dataclasses import replace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import status
from pydantic import ValidationError

from domain.entities.SolutionPreview import SolutionPreview
from domain.entities.TemplateEntity import (
    TemplateEntity,
    TemplateSummary,
    TemplateVersion,
)
from infra.presentation.dtos.template.response import TemplateListItem

TEMPLATE_REPO = "infra.persistence.repositories.TemplateRepositoryImpl"

ECOMMERCE = TemplateSummary(
    slug="ecommerce",
    name="E-commerce simple",
    description="Productos, clientes, pedidos y pagos",
    versions_count=2,
    queries_count=6,
)

TRAVEL_AGENCY = TemplateSummary(
    slug="travel-agency",
    name="Agencia de turismo",
    description="Paquetes, destinos, reservas y clientes",
    versions_count=2,
    queries_count=5,
)


def mock_list_active_summaries(summaries: list[TemplateSummary]) -> AsyncMock:
    """Patch the repository method the use case calls (repository-level mock)."""
    patcher = patch(f"{TEMPLATE_REPO}.list_active_summaries", new_callable=AsyncMock)
    mocked = patcher.start()
    mocked.return_value = summaries
    return mocked, patcher


@pytest.mark.integration
class TestListTemplatesEndpoint:
    """S3/S6.1: active templates ordered by ``order``, counters, no heavy fields."""

    @pytest.mark.asyncio
    async def test_returns_the_summaries_ordered_with_counters_and_no_heavy_fields(
        self, authenticated_client
    ):
        mocked, patcher = mock_list_active_summaries([ECOMMERCE, TRAVEL_AGENCY])
        try:
            response = await authenticated_client.get("/templates")
        finally:
            patcher.stop()

        assert response.status_code == status.HTTP_200_OK
        # Exact body: order (as ordered by the repository), counters and only
        # the contracted keys — no _id, versions or queries.
        assert response.json() == [
            {
                "slug": "ecommerce",
                "name": "E-commerce simple",
                "description": "Productos, clientes, pedidos y pagos",
                "versions_count": 2,
                "queries_count": 6,
            },
            {
                "slug": "travel-agency",
                "name": "Agencia de turismo",
                "description": "Paquetes, destinos, reservas y clientes",
                "versions_count": 2,
                "queries_count": 5,
            },
        ]
        for item in response.json():
            assert list(item) == [
                "slug",
                "name",
                "description",
                "versions_count",
                "queries_count",
            ]
        # The endpoint reads the listing read model and nothing else: the
        # filtering/ordering contract stays with the repository.
        mocked.assert_awaited_once_with()

    @pytest.mark.asyncio
    async def test_empty_collection_returns_200_and_an_empty_list(self, authenticated_client):
        mocked, patcher = mock_list_active_summaries([])
        try:
            response = await authenticated_client.get("/templates")
        finally:
            patcher.stop()

        assert response.status_code == status.HTTP_200_OK
        assert response.json() == []
        mocked.assert_awaited_once_with()

    def test_requires_authentication(self, client):
        """No token → 401. Any authenticated user may list, so 403 does not apply."""
        response = client.get("/templates")

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    @pytest.mark.parametrize(
        "malformed",
        [
            replace(ECOMMERCE, slug=""),
            replace(ECOMMERCE, name=""),
            replace(ECOMMERCE, description=""),
            replace(ECOMMERCE, versions_count=-1),
            replace(ECOMMERCE, queries_count=-1),
        ],
        ids=[
            "empty-slug",
            "empty-name",
            "empty-description",
            "negative-versions-count",
            "negative-queries-count",
        ],
    )
    @pytest.mark.asyncio
    async def test_a_malformed_summary_fails_the_whole_response(
        self, authenticated_client, malformed
    ):
        """S3 strict typing: never a 200 body carrying an invalid row."""
        mocked, patcher = mock_list_active_summaries([ECOMMERCE, malformed])
        try:
            response = await authenticated_client.get("/templates")
        finally:
            patcher.stop()

        assert mocked.await_count == 1
        assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
        body = response.json()
        assert not isinstance(body, list)
        assert body["detail"]
        assert "travel-agency" not in response.text


@pytest.mark.unit
class TestTemplateListItemStrictness:
    """The response DTO owns the S3 types, independent of the endpoint."""

    def test_maps_a_valid_summary(self):
        item = TemplateListItem.from_summary(ECOMMERCE)

        assert item.model_dump() == {
            "slug": "ecommerce",
            "name": "E-commerce simple",
            "description": "Productos, clientes, pedidos y pagos",
            "versions_count": 2,
            "queries_count": 6,
        }

    @pytest.mark.parametrize(
        "malformed",
        [
            replace(ECOMMERCE, slug=""),
            replace(ECOMMERCE, name=""),
            replace(ECOMMERCE, description=""),
            replace(ECOMMERCE, versions_count=-1),
            replace(ECOMMERCE, queries_count=-1),
        ],
        ids=[
            "empty-slug",
            "empty-name",
            "empty-description",
            "negative-versions-count",
            "negative-queries-count",
        ],
    )
    def test_rejects_a_malformed_summary(self, malformed):
        with pytest.raises(ValidationError):
            TemplateListItem.from_summary(malformed)


@pytest.mark.integration
class TestRouteOrdering:
    """Adding ``GET /templates/{slug}`` must not shadow the listing (and vice versa)."""

    @pytest.mark.asyncio
    async def test_the_listing_and_the_detail_routes_stay_distinct(self, authenticated_client):
        detail_template = TemplateEntity(
            slug="ecommerce",
            name="E-commerce simple",
            description="Productos, clientes, pedidos y pagos",
            versions=[
                TemplateVersion(
                    description="project v1.0",
                    purpose="Normalizada: referencias entre colecciones.",
                    submodels=[],
                    preview=SolutionPreview(),
                )
            ],
        )
        list_mock, list_patcher = mock_list_active_summaries([ECOMMERCE])
        detail_patcher = patch(
            f"{TEMPLATE_REPO}.get_active_by_slug", new_callable=AsyncMock
        )
        detail_mock = detail_patcher.start()
        detail_mock.return_value = detail_template
        try:
            listing = await authenticated_client.get("/templates")
            detail = await authenticated_client.get("/templates/ecommerce")
        finally:
            list_patcher.stop()
            detail_patcher.stop()

        # The listing still returns its five-key rows and never reads a full template.
        assert listing.status_code == status.HTTP_200_OK
        assert listing.json() == [
            {
                "slug": "ecommerce",
                "name": "E-commerce simple",
                "description": "Productos, clientes, pedidos y pagos",
                "versions_count": 2,
                "queries_count": 6,
            }
        ]
        assert list_mock.await_count == 1
        assert detail_mock.await_count == 1
        detail_mock.assert_awaited_once_with("ecommerce")

        # The detail route reached the detail use case, not the listing.
        assert detail.status_code == status.HTTP_200_OK
        assert detail.json()["slug"] == "ecommerce"
        assert detail.json()["versions"] == [
            {
                "name": "project v1.0",
                "purpose": "Normalizada: referencias entre colecciones.",
                "tables": [],
                "preview": {"nodes": [], "edges": [], "total_nodes": 0},
            }
        ]
        assert detail.json()["tables_count"] == 0
