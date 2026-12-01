"""
Deleting the version a solution points to as `last_version_saved` must repoint
the solution (and its preview) instead of leaving a dangling reference.
Repositories are mocked at the repository level (AsyncMock).
"""
from unittest.mock import AsyncMock

import pytest

from application.use_cases.version.DeleteVersion import delete_version
from domain.entities.SolutionEntity import SolutionEntity
from domain.entities.VersionEntity import Node, Position, Submodel, VersionEntity

OWNER_ID = "507f1f77bcf86cd799439011"
SOLUTION_ID = "507f1f77bcf86cd799439022"
DELETED_ID = "507f1f77bcf86cd799439044"
REMAINING_ID = "507f1f77bcf86cd799439045"


def make_version(version_id: str, node_ids: list[str] | None = None) -> VersionEntity:
    nodes = [
        Node(id=nid, name=nid, type="table", position=Position(x=0, y=0), cols=[])
        for nid in node_ids or []
    ]
    return VersionEntity(
        id=version_id,
        submodels=[Submodel(nodes=nodes)] if nodes else [],
        description=version_id,
        solution_id=SOLUTION_ID,
    )


def make_repositories(last_version_saved: str, remaining: list[VersionEntity]):
    version_repository = AsyncMock()
    version_repository.get_by_id = AsyncMock(return_value=make_version(DELETED_ID))
    version_repository.get_by_solution_id = AsyncMock(return_value=remaining)

    solution_repository = AsyncMock()
    solution_repository.get_by_id = AsyncMock(return_value=SolutionEntity(
        id=SOLUTION_ID, name="Shop", user_id=OWNER_ID, last_version_saved=last_version_saved,
    ))
    solution_repository.save = AsyncMock(side_effect=lambda entity: entity)
    return version_repository, solution_repository


@pytest.mark.unit
class TestDeleteLastSavedVersion:

    @pytest.mark.asyncio
    async def test_repoints_to_first_remaining_version_with_its_preview(self):
        remaining = [make_version(REMAINING_ID, ["orders"]), make_version("other", ["x"])]
        version_repository, solution_repository = make_repositories(DELETED_ID, remaining)

        await delete_version(version_repository, solution_repository, DELETED_ID, OWNER_ID)

        version_repository.delete.assert_awaited_once_with(DELETED_ID)
        saved = solution_repository.save.await_args.args[0]
        assert saved.last_version_saved == REMAINING_ID
        assert [n.id for n in saved.preview.nodes] == ["orders"]

    @pytest.mark.asyncio
    async def test_clears_reference_when_no_version_remains(self):
        version_repository, solution_repository = make_repositories(DELETED_ID, [])

        await delete_version(version_repository, solution_repository, DELETED_ID, OWNER_ID)

        saved = solution_repository.save.await_args.args[0]
        assert saved.last_version_saved == "unknown"
        assert saved.preview.nodes == []
        assert saved.preview.total_nodes == 0

    @pytest.mark.asyncio
    async def test_leaves_solution_untouched_when_another_version_is_deleted(self):
        version_repository, solution_repository = make_repositories(REMAINING_ID, [make_version(REMAINING_ID)])

        await delete_version(version_repository, solution_repository, DELETED_ID, OWNER_ID)

        version_repository.delete.assert_awaited_once_with(DELETED_ID)
        version_repository.get_by_solution_id.assert_not_awaited()
        solution_repository.save.assert_not_awaited()
