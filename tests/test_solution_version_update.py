"""Regression tests for ``PATCH /solutions/{solution_id}/versions/{version_id}``.

Production bug: renaming a version (body ``{"description": "x"}``, no
submodels) returned HTTP 500:

    File ".../infra/persistence/mappers/VersionMapper.py", line 57, in to_persistence
        'id': n.id,
    AttributeError: 'dict' object has no attribute 'id'

Reason: the version repository reads raw MongoDB dicts and ``to_entity`` left
nodes/edges/positions/cols/nested_nodes as plain dicts, so the unchanged
submodels blew up when the use case re-saved the entity.

These tests pin the HTTP contract: an owner renames a version that has
submodels while the stored diagram is preserved byte-for-byte; anonymous
callers get 401 and non-owners 403 without persisting anything.

Repositories are mocked at the repository level (class methods patched with
``AsyncMock``), never at the Motor level, per the project testing conventions.
"""
from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

import pytest
from bson import ObjectId
from fastapi import status

from domain.entities.SolutionEntity import SolutionEntity
from infra.persistence.mappers.VersionMapper import VersionMapper

OWNER_ID = str(ObjectId())
OTHER_USER_ID = str(ObjectId())
SOLUTION_ID = str(ObjectId())
VERSION_ID = str(ObjectId())

VERSION_PATH = f"/solutions/{SOLUTION_ID}/versions/{VERSION_ID}"

# A stored version document as Motor returns it: submodels with one node
# (columns + nested node) and one edge.
RAW_VERSION = {
    "_id": ObjectId(VERSION_ID),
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
                            "nested_nodes": [],
                            "cardinality": "1 ... N",
                        }
                    ],
                }
            ],
            "edges": [
                {"id": "edge-1", "source": "node-1", "target": "node-1", "cardinality": "1 ... 1"}
            ],
        }
    ],
    "description": "version 1",
    "solution_id": SOLUTION_ID,
}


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


@pytest.mark.integration
class TestUpdateVersionDescriptionOnly:
    """HTTP contract of the version partial-update endpoint."""

    @pytest.mark.asyncio
    async def test_owner_renames_version_keeping_stored_submodels(
        self, authenticated_client, mock_user
    ):
        """Description-only PATCH → 200 and the diagram is re-saved unchanged."""
        captured: dict = {}

        def capture_persisted(entity):
            captured["doc"] = VersionMapper.to_persistence(entity)
            return entity

        with patch(
            'infra.persistence.repositories.SolutionRepositoryImpl.get_by_id',
            new_callable=AsyncMock,
        ) as mock_get_solution, patch(
            'infra.persistence.repositories.SolutionRepositoryImpl.save',
            new_callable=AsyncMock,
        ) as mock_save_solution, patch(
            'infra.persistence.repositories.VersionRepositoryImpl.get_by_id',
            new_callable=AsyncMock,
        ) as mock_get_version, patch(
            'infra.persistence.repositories.VersionRepositoryImpl.save',
            new_callable=AsyncMock,
        ) as mock_save_version:
            mock_get_solution.return_value = make_solution(str(mock_user.id))
            mock_get_version.return_value = VersionMapper.to_entity(RAW_VERSION)
            mock_save_version.side_effect = capture_persisted

            response = await authenticated_client.patch(
                VERSION_PATH,
                json={"description": "renamed"},
            )

            assert response.status_code == status.HTTP_200_OK
            data = response.json()

            mock_get_version.assert_awaited_once_with(VERSION_ID)
            mock_save_version.assert_awaited_once()
            mock_save_solution.assert_awaited_once()

            # Only the description changed in the persisted document.
            assert captured["doc"]["description"] == "renamed"
            assert captured["doc"]["submodels"] == RAW_VERSION["submodels"]
            assert captured["doc"]["solution_id"] == SOLUTION_ID

            # The response carries the stored diagram and the new description.
            assert data["_id"] == VERSION_ID
            assert data["description"] == "renamed"
            assert data["solution_id"] == SOLUTION_ID
            assert data["submodels"] == RAW_VERSION["submodels"]

    @pytest.mark.asyncio
    async def test_anonymous_request_is_rejected(self, async_client):
        """No token → 401 and nothing persisted."""
        with patch(
            'infra.persistence.repositories.VersionRepositoryImpl.save',
            new_callable=AsyncMock,
        ) as mock_save_version:
            response = await async_client.patch(
                VERSION_PATH,
                json={"description": "renamed"},
            )

            assert response.status_code == status.HTTP_401_UNAUTHORIZED
            mock_save_version.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_non_owner_cannot_rename_version(self, authenticated_client, mock_user):
        """A solution owned by someone else → 403 and nothing persisted."""
        with patch(
            'infra.persistence.repositories.SolutionRepositoryImpl.get_by_id',
            new_callable=AsyncMock,
        ) as mock_get_solution, patch(
            'infra.persistence.repositories.SolutionRepositoryImpl.save',
            new_callable=AsyncMock,
        ) as mock_save_solution, patch(
            'infra.persistence.repositories.VersionRepositoryImpl.get_by_id',
            new_callable=AsyncMock,
        ) as mock_get_version, patch(
            'infra.persistence.repositories.VersionRepositoryImpl.save',
            new_callable=AsyncMock,
        ) as mock_save_version:
            mock_get_solution.return_value = make_solution(OTHER_USER_ID)

            response = await authenticated_client.patch(
                VERSION_PATH,
                json={"description": "renamed"},
            )

            assert response.status_code == status.HTTP_403_FORBIDDEN
            assert response.json()["detail"] == "Not authorized to modify this solution"
            mock_get_version.assert_not_awaited()
            mock_save_version.assert_not_awaited()
            mock_save_solution.assert_not_awaited()
