"""Regression tests for ``POST /solutions/{solution_id}/versions``.

Production bug (server log): creating a version — either empty or a copy of the
version the user currently has open — returned HTTP 500:

    File ".../infra/presentation/routers/solution.py", line 221, ...
        version_entity = await create_version(
    TypeError: create_version() takes 3 positional arguments but 4 were given

``create_version`` was migrated to ``CreateVersionCommand`` (submodels,
description, solution_id, current_user_id), but this router endpoint kept the
old positional call ``(version_repo, solution_repo, request, user_id)``.

These tests pin the HTTP contract through the public interface: an owner
creates a version (empty and copied submodels) and gets 201 with the new
version persisted against the solution id from the URL path and the solution
re-saved with ``last_version_saved`` pointing at that version; anonymous
callers get 401 and non-owners 403 without persisting a version.

Repositories are mocked at the repository level (class methods patched with
``AsyncMock``), never at the Motor level, per the project testing conventions.
"""
from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

import pytest
from bson import ObjectId
from fastapi import status

from domain.entities.SolutionEntity import SolutionEntity

OWNER_ID = str(ObjectId())
OTHER_USER_ID = str(ObjectId())
SOLUTION_ID = str(ObjectId())
NEW_VERSION_ID = str(ObjectId())

VERSION_PATH = f"/solutions/{SOLUTION_ID}/versions"


def make_solution(user_id: str, solution_id: str = SOLUTION_ID) -> SolutionEntity:
    """Build a solution owned by ``user_id``."""
    return SolutionEntity(
        id=solution_id,
        name="Test Solution",
        user_id=user_id,
        last_version_saved="previous-version",
        src_img="",
        last_updated_at=datetime.now(UTC),
        versions=[],
    )


def version_payload(description: str, submodels: list[dict]) -> dict:
    """Request body accepted by the endpoint (solution_id comes from the URL)."""
    return {
        "submodels": submodels,
        "description": description,
        "solution_id": SOLUTION_ID,
    }


# A copy of an existing version: one node with one column plus one edge.
COPIED_SUBMODELS = [
    {
        "nodes": [
            {
                "id": "node-1",
                "name": "User",
                "type": "entity",
                "position": {"x": 10.0, "y": 20.0},
                "cols": [{"id": "col-1", "name": "id", "type": "int"}],
                "nested_nodes": None,
            }
        ],
        "edges": [
            {"id": "edge-1", "source": "node-1", "target": "node-1"},
        ],
    }
]


@pytest.mark.integration
class TestCreateVersionForSolution:
    """HTTP contract of the solution-scoped version creation endpoint."""

    @pytest.mark.asyncio
    async def test_owner_creates_empty_version(self, authenticated_client, mock_user):
        """Empty version (no submodels) → 201, persisted and linked to the solution."""
        with patch(
            'infra.persistence.repositories.SolutionRepositoryImpl.get_by_id',
            new_callable=AsyncMock,
        ) as mock_get_solution, patch(
            'infra.persistence.repositories.SolutionRepositoryImpl.save',
            new_callable=AsyncMock,
        ) as mock_save_solution, patch(
            'infra.persistence.repositories.VersionRepositoryImpl.save',
            new_callable=AsyncMock,
        ) as mock_save_version:
            mock_get_solution.return_value = make_solution(str(mock_user.id))
            mock_save_version.side_effect = lambda entity: entity

            response = await authenticated_client.post(
                VERSION_PATH,
                json=version_payload("version 2", []),
            )

            assert response.status_code == status.HTTP_201_CREATED
            data = response.json()

            mock_save_version.assert_awaited_once()
            saved_version = mock_save_version.await_args.args[0]
            assert saved_version.solution_id == SOLUTION_ID
            assert saved_version.description == "version 2"
            assert saved_version.submodels == []
            assert ObjectId.is_valid(saved_version.id)

            assert data["_id"] == saved_version.id
            assert data["solution_id"] == SOLUTION_ID
            assert data["description"] == "version 2"
            assert data["submodels"] == []

            # last_version_saved must point at the newly created version.
            mock_save_solution.assert_awaited_once()
            persisted_solution = mock_save_solution.await_args.args[0]
            assert persisted_solution.id == SOLUTION_ID
            assert persisted_solution.last_version_saved == saved_version.id

    @pytest.mark.asyncio
    async def test_owner_creates_copied_version_with_submodels(self, authenticated_client, mock_user):
        """Copy of the current version (non-empty submodels) → 201 with submodels persisted."""
        with patch(
            'infra.persistence.repositories.SolutionRepositoryImpl.get_by_id',
            new_callable=AsyncMock,
        ) as mock_get_solution, patch(
            'infra.persistence.repositories.SolutionRepositoryImpl.save',
            new_callable=AsyncMock,
        ) as mock_save_solution, patch(
            'infra.persistence.repositories.VersionRepositoryImpl.save',
            new_callable=AsyncMock,
        ) as mock_save_version:
            mock_get_solution.return_value = make_solution(str(mock_user.id))
            mock_save_version.side_effect = lambda entity: entity

            response = await authenticated_client.post(
                VERSION_PATH,
                json=version_payload("copia de version 1", COPIED_SUBMODELS),
            )

            assert response.status_code == status.HTTP_201_CREATED
            data = response.json()

            mock_save_version.assert_awaited_once()
            saved_version = mock_save_version.await_args.args[0]
            assert saved_version.solution_id == SOLUTION_ID
            assert len(saved_version.submodels) == 1
            assert saved_version.submodels[0].nodes[0].name == "User"
            assert saved_version.submodels[0].nodes[0].cols[0].id == "col-1"
            assert saved_version.submodels[0].edges[0].id == "edge-1"

            assert data["_id"] == saved_version.id
            assert len(data["submodels"]) == 1
            node = data["submodels"][0]["nodes"][0]
            assert node["id"] == "node-1"
            assert node["position"] == {"x": 10.0, "y": 20.0}
            assert node["cols"] == [{"id": "col-1", "name": "id", "type": "int"}]
            assert data["submodels"][0]["edges"][0]["id"] == "edge-1"

            mock_save_solution.assert_awaited_once()
            persisted_solution = mock_save_solution.await_args.args[0]
            assert persisted_solution.last_version_saved == saved_version.id

    @pytest.mark.asyncio
    async def test_anonymous_request_is_rejected(self, async_client):
        """No token → 401 and no version persisted."""
        with patch(
            'infra.persistence.repositories.VersionRepositoryImpl.save',
            new_callable=AsyncMock,
        ) as mock_save_version:
            response = await async_client.post(
                VERSION_PATH,
                json=version_payload("version 2", []),
            )

            assert response.status_code == status.HTTP_401_UNAUTHORIZED
            mock_save_version.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_non_owner_cannot_create_version(self, authenticated_client, mock_user):
        """A solution owned by someone else → 403 and nothing persisted."""
        with patch(
            'infra.persistence.repositories.SolutionRepositoryImpl.get_by_id',
            new_callable=AsyncMock,
        ) as mock_get_solution, patch(
            'infra.persistence.repositories.SolutionRepositoryImpl.save',
            new_callable=AsyncMock,
        ) as mock_save_solution, patch(
            'infra.persistence.repositories.VersionRepositoryImpl.save',
            new_callable=AsyncMock,
        ) as mock_save_version:
            mock_get_solution.return_value = make_solution(OTHER_USER_ID)

            response = await authenticated_client.post(
                VERSION_PATH,
                json=version_payload("version 2", []),
            )

            assert response.status_code == status.HTTP_403_FORBIDDEN
            assert response.json()["detail"] == "Not authorized to create versions for this solution"
            mock_save_version.assert_not_awaited()
            mock_save_solution.assert_not_awaited()
