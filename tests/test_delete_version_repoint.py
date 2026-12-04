"""DELETE /versions/{id} keeps the solution's last saved version valid (#63)."""
from unittest.mock import AsyncMock, patch

import pytest
from bson import ObjectId
from fastapi import status

from domain.entities.SolutionEntity import SolutionEntity
from domain.entities.VersionEntity import Submodel, VersionEntity

SOLUTION_ID = str(ObjectId())
DELETED_ID = str(ObjectId())
REMAINING_ID = str(ObjectId())

SOLUTION_REPO = "infra.persistence.repositories.SolutionRepositoryImpl"
VERSION_REPO = "infra.persistence.repositories.VersionRepositoryImpl"


def version(version_id: str, nodes: list[dict] | None = None) -> VersionEntity:
    return VersionEntity(
        id=version_id,
        submodels=[Submodel(nodes=nodes or [])],
        description="project v1.0",
        solution_id=SOLUTION_ID,
    )


def solution(owner_id: str, last_saved: str) -> SolutionEntity:
    return SolutionEntity(id=SOLUTION_ID, name="Shop", user_id=owner_id, last_version_saved=last_saved)


REMAINING_NODE = {
    "id": "users",
    "name": "users",
    "type": "table",
    "position": {"x": 1, "y": 2},
    "cols": [{"id": "c", "name": "user_id", "type": "PK"}],
    "nested_nodes": [],
}


@pytest.mark.integration
class TestDeleteVersionRepointsSolution:
    async def _delete(self, client, owner_id: str, last_saved: str, remaining: list[VersionEntity]):
        with patch(f"{VERSION_REPO}.get_by_id", new_callable=AsyncMock) as mock_get_version, patch(
            f"{VERSION_REPO}.delete", new_callable=AsyncMock
        ) as mock_delete, patch(
            f"{VERSION_REPO}.get_by_solution_id", new_callable=AsyncMock
        ) as mock_remaining, patch(
            f"{SOLUTION_REPO}.get_by_id", new_callable=AsyncMock
        ) as mock_get_solution, patch(f"{SOLUTION_REPO}.save", new_callable=AsyncMock) as mock_save:
            mock_get_version.return_value = version(DELETED_ID)
            mock_get_solution.return_value = solution(owner_id, last_saved)
            mock_remaining.return_value = remaining
            mock_save.side_effect = lambda entity: entity

            response = await client.delete(f"/versions/{DELETED_ID}")

        return response, mock_delete, mock_save

    @pytest.mark.asyncio
    async def test_deleting_the_last_saved_version_repoints_to_a_remaining_one(
        self, authenticated_client, mock_user
    ):
        response, mock_delete, mock_save = await self._delete(
            authenticated_client,
            str(mock_user.id),
            last_saved=DELETED_ID,
            remaining=[version(REMAINING_ID, [REMAINING_NODE])],
        )

        assert response.status_code == status.HTTP_204_NO_CONTENT
        mock_delete.assert_awaited_once_with(DELETED_ID)
        saved = mock_save.await_args.args[0]
        assert saved.last_version_saved == REMAINING_ID
        assert [n.id for n in saved.preview.nodes] == ["users"]

    @pytest.mark.asyncio
    async def test_deleting_the_only_version_clears_the_preview(self, authenticated_client, mock_user):
        response, _, mock_save = await self._delete(
            authenticated_client, str(mock_user.id), last_saved=DELETED_ID, remaining=[]
        )

        assert response.status_code == status.HTTP_204_NO_CONTENT
        saved = mock_save.await_args.args[0]
        assert saved.last_version_saved == "unknown"
        assert saved.preview is None

    @pytest.mark.asyncio
    async def test_deleting_another_version_leaves_the_solution_alone(
        self, authenticated_client, mock_user
    ):
        response, mock_delete, mock_save = await self._delete(
            authenticated_client, str(mock_user.id), last_saved=REMAINING_ID, remaining=[]
        )

        assert response.status_code == status.HTTP_204_NO_CONTENT
        mock_delete.assert_awaited_once()
        mock_save.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_non_owner_cannot_delete(self, authenticated_client):
        response, mock_delete, mock_save = await self._delete(
            authenticated_client, str(ObjectId()), last_saved=DELETED_ID, remaining=[]
        )

        assert response.status_code == status.HTTP_403_FORBIDDEN
        mock_delete.assert_not_awaited()
        mock_save.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_anonymous_request_is_rejected(self, async_client):
        response = await async_client.delete(f"/versions/{DELETED_ID}")

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
