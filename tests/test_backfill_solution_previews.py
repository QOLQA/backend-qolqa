"""
Unit tests for the decision logic of scripts/backfill_solution_previews.py.
The DB loop is a thin wrapper around plan_solution, which is pure.
"""
import pytest
from bson import ObjectId

from scripts.backfill_solution_previews import plan_solution

SOLUTION = {"_id": ObjectId(), "name": "Shop", "last_version_saved": "x"}


def version_raw(node_ids: list[str]) -> dict:
    return {
        "_id": ObjectId(),
        "description": "v1",
        "solution_id": str(SOLUTION["_id"]),
        "submodels": [{
            "nodes": [
                {"id": n, "name": n, "type": "table", "position": {"x": 0, "y": 0}, "cols": []}
                for n in node_ids
            ],
            "edges": [],
        }],
    }


@pytest.mark.unit
class TestPlanSolution:

    def test_builds_preview_from_last_saved_version(self):
        plan = plan_solution(SOLUTION, version_raw(["a", "b"]), repointed=False)

        assert plan.status == "ok"
        assert [n["id"] for n in plan.changes["preview"]["nodes"]] == ["a", "b"]
        assert "last_version_saved" not in plan.changes

    def test_repoints_when_falling_back_to_another_version(self):
        fallback = version_raw(["a"])

        plan = plan_solution(SOLUTION, fallback, repointed=True)

        assert plan.status == "repointed"
        assert plan.changes["last_version_saved"] == str(fallback["_id"])

    def test_solution_without_versions_gets_empty_preview(self):
        plan = plan_solution(SOLUTION, None, repointed=False)

        assert plan.status == "no-version"
        assert plan.changes == {"preview": {"nodes": [], "edges": [], "total_nodes": 0}}

    def test_malformed_version_is_reported_and_not_written(self):
        broken = {"_id": ObjectId(), "solution_id": "s", "submodels": [{"nodes": [{"id": "a"}], "edges": []}]}

        plan = plan_solution(SOLUTION, broken, repointed=False)

        assert plan.status == "failed"
        assert plan.changes is None
