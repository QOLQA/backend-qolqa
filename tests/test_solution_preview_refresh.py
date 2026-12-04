"""Every path that saves a version refreshes its solution's preview (#63).

Repositories are mocked at the repository level with AsyncMock.
"""
from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

import pytest
from bson import ObjectId
from fastapi import status

from domain.entities.SolutionEntity import SolutionEntity
from domain.entities.VersionEntity import VersionEntity
from domain.errors import Missing

SOLUTION_ID = str(ObjectId())
VERSION_ID = str(ObjectId())

SOLUTION_REPO = "infra.persistence.repositories.SolutionRepositoryImpl"
VERSION_REPO = "infra.persistence.repositories.VersionRepositoryImpl"

SUBMODELS = [
    {
        "nodes": [
            {
                "id": "users",
                "name": "users",
                "type": "table",
                "position": {"x": 10.0, "y": 20.0},
                "cols": [
                    {"id": "c1", "name": "user_id", "type": "PK"},
                    {"id": "c2", "name": "email", "type": "string"},
                ],
                "nested_nodes": [],
            },
            {
                "id": "orders",
                "name": "orders",
                "type": "table",
                "position": {"x": 300.0, "y": 20.0},
                "cols": [{"id": "c3", "name": "order_id", "type": "PK"}],
                "nested_nodes": [],
            },
        ],
        "edges": [{"id": "e1", "source": "users", "target": "orders"}],
    }
]

EXPECTED_PREVIEW = {
    "nodes": [
        {"id": "users", "x": 10.0, "y": 20.0, "submodel": 0, "cols": 2, "nested_rows": 0},
        {"id": "orders", "x": 300.0, "y": 20.0, "submodel": 0, "cols": 1, "nested_rows": 0},
    ],
    "edges": [{"source": "users", "target": "orders"}],
    "total_nodes": 2,
}


def make_solution(user_id: str) -> SolutionEntity:
    return SolutionEntity(
        id=SOLUTION_ID,
        name="Shop",
        user_id=user_id,
        last_version_saved="older-version",
        last_updated_at=datetime.now(UTC),
    )


def saved_solution(mock_save: AsyncMock) -> SolutionEntity:
    mock_save.assert_awaited_once()
    return mock_save.await_args.args[0]


@pytest.mark.integration
class TestCreateVersionRefreshesPreview:
    @pytest.mark.asyncio
    async def test_duplicated_version_becomes_last_saved_with_its_preview(
        self, authenticated_client, mock_user
    ):
        with patch(f"{SOLUTION_REPO}.get_by_id", new_callable=AsyncMock) as mock_get, patch(
            f"{SOLUTION_REPO}.save", new_callable=AsyncMock
        ) as mock_save, patch(f"{VERSION_REPO}.save", new_callable=AsyncMock) as mock_save_version:
            mock_get.return_value = make_solution(str(mock_user.id))
            mock_save_version.side_effect = lambda entity: entity
            mock_save.side_effect = lambda entity: entity

            response = await authenticated_client.post(
                f"/solutions/{SOLUTION_ID}/versions",
                json={"submodels": SUBMODELS, "description": "project v1.1", "solution_id": SOLUTION_ID},
            )

        assert response.status_code == status.HTTP_201_CREATED
        solution = saved_solution(mock_save)
        assert solution.last_version_saved == response.json()["_id"]
        assert solution.preview.to_dict() == EXPECTED_PREVIEW


@pytest.mark.integration
class TestUpdateVersionRefreshesPreview:
    def stored_version(self) -> VersionEntity:
        return VersionEntity(
            id=VERSION_ID, submodels=[], description="project v1.0", solution_id=SOLUTION_ID
        )

    @pytest.mark.asyncio
    async def test_saving_a_version_refreshes_the_preview(self, authenticated_client, mock_user):
        with patch(f"{SOLUTION_REPO}.get_by_id", new_callable=AsyncMock) as mock_get, patch(
            f"{SOLUTION_REPO}.save", new_callable=AsyncMock
        ) as mock_save, patch(
            f"{VERSION_REPO}.get_by_id", new_callable=AsyncMock
        ) as mock_get_version, patch(
            f"{VERSION_REPO}.save", new_callable=AsyncMock
        ) as mock_save_version:
            mock_get.return_value = make_solution(str(mock_user.id))
            mock_get_version.return_value = self.stored_version()
            mock_save_version.side_effect = lambda entity: entity
            mock_save.side_effect = lambda entity: entity

            response = await authenticated_client.patch(
                f"/solutions/{SOLUTION_ID}/versions/{VERSION_ID}",
                json={"submodels": SUBMODELS},
            )

        assert response.status_code == status.HTTP_200_OK
        solution = saved_solution(mock_save)
        assert solution.last_version_saved == VERSION_ID
        assert solution.preview.to_dict() == EXPECTED_PREVIEW

    @pytest.mark.asyncio
    async def test_failed_update_leaves_the_solution_untouched(self, authenticated_client, mock_user):
        with patch(f"{SOLUTION_REPO}.get_by_id", new_callable=AsyncMock) as mock_get, patch(
            f"{SOLUTION_REPO}.save", new_callable=AsyncMock
        ) as mock_save, patch(
            f"{VERSION_REPO}.get_by_id", new_callable=AsyncMock
        ) as mock_get_version:
            mock_get.return_value = make_solution(str(mock_user.id))
            mock_get_version.side_effect = Missing(msg="no such version")

            response = await authenticated_client.patch(
                f"/solutions/{SOLUTION_ID}/versions/{VERSION_ID}",
                json={"submodels": SUBMODELS},
            )

        assert response.status_code == status.HTTP_404_NOT_FOUND
        mock_save.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_anonymous_request_is_rejected(self, async_client):
        response = await async_client.patch(
            f"/solutions/{SOLUTION_ID}/versions/{VERSION_ID}", json={"submodels": []}
        )

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    @pytest.mark.asyncio
    async def test_non_owner_cannot_refresh_the_preview(self, authenticated_client):
        with patch(f"{SOLUTION_REPO}.get_by_id", new_callable=AsyncMock) as mock_get, patch(
            f"{SOLUTION_REPO}.save", new_callable=AsyncMock
        ) as mock_save:
            mock_get.return_value = make_solution(str(ObjectId()))

            response = await authenticated_client.patch(
                f"/solutions/{SOLUTION_ID}/versions/{VERSION_ID}",
                json={"submodels": SUBMODELS},
            )

        assert response.status_code == status.HTTP_403_FORBIDDEN
        mock_save.assert_not_awaited()


@pytest.mark.integration
class TestCreateSolutionPreview:
    @pytest.mark.asyncio
    async def test_new_solution_starts_with_an_empty_preview(self, authenticated_client, mock_user):
        stored: dict[str, SolutionEntity] = {}

        def save_solution(entity: SolutionEntity) -> SolutionEntity:
            stored[entity.id] = entity
            return entity

        with patch(f"{SOLUTION_REPO}.save", new_callable=AsyncMock) as mock_save, patch(
            f"{SOLUTION_REPO}.get_by_id", new_callable=AsyncMock
        ) as mock_get, patch(f"{VERSION_REPO}.save", new_callable=AsyncMock) as mock_save_version:
            mock_save.side_effect = save_solution
            # create_version re-reads the solution to check ownership
            mock_get.side_effect = lambda solution_id: stored[solution_id]
            mock_save_version.side_effect = lambda entity: entity

            response = await authenticated_client.post("/solutions", json={"name": "Shop"})

        assert response.status_code == status.HTTP_201_CREATED
        assert response.json()["preview"] == {"nodes": [], "edges": [], "total_nodes": 0}
