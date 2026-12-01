"""
Endpoint tests for POST /solutions/{solution_id}/versions — the route the editor
uses to create an empty version and to duplicate the current one.
"""
from unittest.mock import AsyncMock, patch

import pytest

from domain.entities.SolutionEntity import SolutionEntity
from domain.entities.VersionEntity import VersionEntity

OTHER_USER_ID = "507f1f77bcf86cd799439099"
SOLUTION_ID = "507f1f77bcf86cd799439022"
NEW_VERSION_ID = "507f1f77bcf86cd799439066"


def make_solution(user_id: str) -> SolutionEntity:
    return SolutionEntity(id=SOLUTION_ID, name="Shop", user_id=user_id, versions=[])


def make_version() -> VersionEntity:
    return VersionEntity(id=NEW_VERSION_ID, submodels=[], description="project v2.0", solution_id=SOLUTION_ID)


BODY = {"submodels": [], "description": "project v2.0", "solution_id": SOLUTION_ID}


@pytest.mark.integration
class TestCreateVersionForSolution:

    @pytest.mark.asyncio
    async def test_owner_creates_version_and_it_becomes_the_last_saved(self, authenticated_client, mock_user):
        with patch('infra.persistence.repositories.SolutionRepositoryImpl.get_by_id', new_callable=AsyncMock) as get_solution, \
             patch('infra.persistence.repositories.SolutionRepositoryImpl.save', new_callable=AsyncMock) as save_solution, \
             patch('infra.persistence.repositories.VersionRepositoryImpl.save', new_callable=AsyncMock) as save_version:
            get_solution.return_value = make_solution(str(mock_user.id))
            save_version.return_value = make_version()
            save_solution.side_effect = lambda entity: entity

            response = await authenticated_client.post(f"/solutions/{SOLUTION_ID}/versions", json=BODY)

            assert response.status_code == 201
            assert response.json()["_id"] == NEW_VERSION_ID
            saved = save_solution.await_args.args[0]
            assert saved.last_version_saved == NEW_VERSION_ID

    @pytest.mark.asyncio
    async def test_non_owner_gets_403(self, authenticated_client):
        with patch('infra.persistence.repositories.SolutionRepositoryImpl.get_by_id', new_callable=AsyncMock) as get_solution, \
             patch('infra.persistence.repositories.VersionRepositoryImpl.save', new_callable=AsyncMock) as save_version:
            get_solution.return_value = make_solution(OTHER_USER_ID)

            response = await authenticated_client.post(f"/solutions/{SOLUTION_ID}/versions", json=BODY)

            assert response.status_code == 403
            save_version.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_anonymous_user_gets_401(self, async_client):
        response = await async_client.post(f"/solutions/{SOLUTION_ID}/versions", json=BODY)

        assert response.status_code == 401
