"""
Unit tests for the mark_version_as_last_saved use case and the entity rule
behind it. Repositories are mocked at the repository level (AsyncMock).
"""
from unittest.mock import AsyncMock

import pytest

from application.use_cases.solution.MarkVersionAsLastSaved import (
    mark_version_as_last_saved,
)
from domain.entities.SolutionEntity import SolutionEntity
from domain.entities.VersionEntity import Edge, Node, Position, Submodel, VersionEntity

SOLUTION_ID = "507f1f77bcf86cd799439022"
VERSION_ID = "507f1f77bcf86cd799439044"


def table(nid: str) -> Node:
    return Node(id=nid, name=nid, type="table", position=Position(x=0, y=0), cols=[])


def make_version(submodels: list[Submodel], solution_id: str = SOLUTION_ID) -> VersionEntity:
    return VersionEntity(id=VERSION_ID, submodels=submodels, description="v1", solution_id=solution_id)


def make_solution() -> SolutionEntity:
    return SolutionEntity(id=SOLUTION_ID, name="Shop", user_id="u1")


@pytest.mark.unit
class TestMarkVersionAsLastSaved:

    @pytest.mark.asyncio
    async def test_stores_version_id_and_its_preview_in_one_save(self):
        solution_repository = AsyncMock()
        solution_repository.save = AsyncMock(side_effect=lambda entity: entity)
        version = make_version([Submodel(
            nodes=[table("a"), table("b")],
            edges=[Edge(id="e", source="a", target="b")],
        )])

        result = await mark_version_as_last_saved(solution_repository, make_solution(), version)

        solution_repository.save.assert_awaited_once()
        assert result.last_version_saved == VERSION_ID
        assert [n.id for n in result.preview.nodes] == ["a", "b"]
        assert [(e.source, e.target) for e in result.preview.edges] == [("a", "b")]

    @pytest.mark.asyncio
    async def test_empty_version_stores_empty_preview(self):
        solution_repository = AsyncMock()
        solution_repository.save = AsyncMock(side_effect=lambda entity: entity)

        result = await mark_version_as_last_saved(solution_repository, make_solution(), make_version([]))

        assert result.preview.nodes == []
        assert result.preview.total_nodes == 0


@pytest.mark.unit
class TestRecordSavedVersion:

    def test_rejects_a_version_of_another_solution(self):
        solution = make_solution()

        with pytest.raises(ValueError):
            solution.record_saved_version(make_version([], solution_id="another"))

        assert solution.preview is None
