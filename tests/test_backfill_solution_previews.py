"""Planning logic of scripts/backfill_solution_previews.py (no database involved)."""
import importlib.util
from pathlib import Path

from bson import ObjectId

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "backfill_solution_previews.py"
spec = importlib.util.spec_from_file_location("backfill_solution_previews", SCRIPT)
backfill = importlib.util.module_from_spec(spec)
spec.loader.exec_module(backfill)


def version_doc(solution_id, table_names):
    return {
        "_id": ObjectId(),
        "description": "project v1.0",
        "solution_id": str(solution_id),
        "submodels": [
            {
                "nodes": [
                    {
                        "id": name,
                        "name": name,
                        "type": "table",
                        "position": {"x": 0, "y": 0},
                        "cols": [{"id": "c", "name": "pk", "type": "PK"}],
                        "nested_nodes": [],
                    }
                    for name in table_names
                ],
                "edges": [],
            }
        ],
    }


def solution_doc(last_saved, preview=None):
    doc = {"_id": ObjectId(), "name": "Shop", "last_version_saved": str(last_saved)}
    if preview is not None:
        doc["preview"] = preview
    return doc


def table_ids(plan):
    return [n["id"] for n in plan.preview["nodes"]]


def test_uses_the_last_saved_version():
    first = version_doc("s", ["a"])
    second = version_doc("s", ["b", "c"])

    plan = backfill.plan_update(solution_doc(second["_id"]), [first, second], recompute=False)

    assert plan.version_id == str(second["_id"])
    assert table_ids(plan) == ["b", "c"]


def test_falls_back_to_the_first_version_when_last_saved_is_missing():
    first = version_doc("s", ["a"])

    plan = backfill.plan_update(solution_doc("unknown"), [first], recompute=False)

    assert plan.version_id == str(first["_id"])
    assert table_ids(plan) == ["a"]


def test_skips_solutions_that_already_have_a_preview():
    version = version_doc("s", ["a"])
    solution = solution_doc(version["_id"], preview={"nodes": [], "edges": [], "total_nodes": 0})

    assert backfill.plan_update(solution, [version], recompute=False) is None


def test_recompute_updates_a_stale_preview_but_not_a_current_one():
    version = version_doc("s", ["a"])
    stale = solution_doc(version["_id"], preview={"nodes": [], "edges": [], "total_nodes": 0})

    plan = backfill.plan_update(stale, [version], recompute=True)
    assert table_ids(plan) == ["a"]

    current = solution_doc(version["_id"], preview=plan.preview)
    assert backfill.plan_update(current, [version], recompute=True) is None


def test_solution_without_versions_is_skipped():
    assert backfill.plan_update(solution_doc("unknown"), [], recompute=True) is None
