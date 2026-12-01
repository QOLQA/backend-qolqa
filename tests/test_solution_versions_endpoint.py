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
            assert saved.preview is not None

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


SAVED_VERSION_ID = "507f1f77bcf86cd799439044"
SAVED_SUBMODELS = [{
    "nodes": [
        {"id": "users", "name": "users", "type": "table", "position": {"x": 10, "y": 20}, "cols": []},
        {"id": "orders", "name": "orders", "type": "table", "position": {"x": 300, "y": 20}, "cols": []},
    ],
    "edges": [{"id": "e1", "source": "orders", "target": "users"}],
}]


@pytest.mark.integration
class TestSaveSolutionVersion:

    @pytest.mark.asyncio
    async def test_saving_refreshes_last_saved_version_and_preview(self, authenticated_client, mock_user):
        from domain.entities.VersionEntity import Edge, Node, Position, Submodel

        saved_version = VersionEntity(
            id=SAVED_VERSION_ID,
            submodels=[Submodel(
                nodes=[
                    Node(id="users", name="users", type="table", position=Position(x=10, y=20), cols=[]),
                    Node(id="orders", name="orders", type="table", position=Position(x=300, y=20), cols=[]),
                ],
                edges=[Edge(id="e1", source="orders", target="users")],
            )],
            description="project v1.0",
            solution_id=SOLUTION_ID,
        )
        with patch('infra.persistence.repositories.SolutionRepositoryImpl.get_by_id', new_callable=AsyncMock) as get_solution, \
             patch('infra.persistence.repositories.SolutionRepositoryImpl.save', new_callable=AsyncMock) as save_solution, \
             patch('infra.persistence.repositories.VersionRepositoryImpl.get_by_id', new_callable=AsyncMock) as get_version, \
             patch('infra.presentation.routers.solution.update_version', new_callable=AsyncMock) as update_version:
            get_solution.return_value = make_solution(str(mock_user.id))
            get_version.return_value = saved_version
            update_version.return_value = saved_version
            save_solution.side_effect = lambda entity: entity

            response = await authenticated_client.patch(
                f"/solutions/{SOLUTION_ID}/versions/{SAVED_VERSION_ID}",
                json={"submodels": SAVED_SUBMODELS},
            )

            assert response.status_code == 200
            saved = save_solution.await_args.args[0]
            assert saved.last_version_saved == SAVED_VERSION_ID
            assert [n.id for n in saved.preview.nodes] == ["users", "orders"]
            assert saved.preview.edges[0].source == "orders"

    @pytest.mark.asyncio
    async def test_version_of_another_solution_gets_404_and_is_not_updated(self, authenticated_client, mock_user):
        with patch('infra.persistence.repositories.SolutionRepositoryImpl.get_by_id', new_callable=AsyncMock) as get_solution, \
             patch('infra.persistence.repositories.VersionRepositoryImpl.get_by_id', new_callable=AsyncMock) as get_version, \
             patch('infra.presentation.routers.solution.update_version', new_callable=AsyncMock) as update_version:
            get_solution.return_value = make_solution(str(mock_user.id))
            get_version.return_value = VersionEntity(
                id=SAVED_VERSION_ID, submodels=[], description="v", solution_id="507f1f77bcf86cd799439055",
            )

            response = await authenticated_client.patch(
                f"/solutions/{SOLUTION_ID}/versions/{SAVED_VERSION_ID}",
                json={"description": "renamed"},
            )

            assert response.status_code == 404
            update_version.assert_not_awaited()


@pytest.mark.integration
class TestCreateSolutionInitialVersion:

    @pytest.mark.asyncio
    async def test_new_solution_starts_with_project_v1_0(self, authenticated_client, mock_user):
        solution = make_solution(str(mock_user.id))
        with patch('infra.persistence.repositories.SolutionRepositoryImpl.save', new_callable=AsyncMock) as save_solution, \
             patch('infra.persistence.repositories.SolutionRepositoryImpl.get_by_id', new_callable=AsyncMock) as get_solution, \
             patch('infra.persistence.repositories.VersionRepositoryImpl.save', new_callable=AsyncMock) as save_version:
            save_solution.side_effect = lambda entity: solution if entity.id != SOLUTION_ID else entity
            get_solution.return_value = solution
            save_version.side_effect = lambda entity: entity

            response = await authenticated_client.post("/solutions", json={"name": "Shop"})

            assert response.status_code == 201
            assert save_version.await_args.args[0].description == "project v1.0"
