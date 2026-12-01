"""Backfill `preview` on solutions saved before thumbnails were drawn from the diagram.

New saves keep the preview up to date; this fills it in once for existing
solutions, from the version in `last_version_saved`. If that version no longer
exists (deleted before the repoint fix), the solution is repointed to its first
remaining version, matching what the editor does after a delete.

Usage (from the backend-qolqa folder, reads DATABASE_URL from .env):

  python3 scripts/backfill_solution_previews.py --dry-run   # print, write nothing
  python3 scripts/backfill_solution_previews.py             # apply
  python3 scripts/backfill_solution_previews.py --force     # also rebuild existing previews
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

from domain.entities.SolutionPreview import SolutionPreview
from infra.persistence.mappers import SolutionMapper, VersionMapper

DB_NAME = "qolqa"


@dataclass
class Summary:
    scanned: int = 0
    updated: int = 0
    repointed: int = 0
    without_versions: int = 0
    failed: int = 0
    failures: list[str] = field(default_factory=list)


@dataclass
class Plan:
    """What to write for one solution; `changes` is None when nothing can be written."""

    changes: dict | None
    status: str  # "ok" | "repointed" | "no-version" | "failed"
    detail: str = ""


def plan_solution(solution_raw: dict, version_raw: dict | None, repointed: bool) -> Plan:
    """Decide the $set for one solution, given the version its preview must come from."""
    if version_raw is None:
        return Plan(
            changes={"preview": SolutionMapper.preview_to_raw(SolutionPreview())},
            status="no-version",
        )

    try:
        version = VersionMapper.to_entity(version_raw)
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        return Plan(changes=None, status="failed", detail=f"version {version_raw.get('_id')}: {exc!r}")

    preview = SolutionPreview.from_submodels(version.submodels)
    changes: dict = {"preview": SolutionMapper.preview_to_raw(preview)}
    if repointed:
        changes["last_version_saved"] = version.id

    return Plan(
        changes=changes,
        status="repointed" if repointed else "ok",
        detail=f"{len(preview.nodes)}/{preview.total_nodes} nodes, {len(preview.edges)} edges",
    )


async def find_source_version(db: AsyncIOMotorDatabase, solution_raw: dict) -> tuple[dict | None, bool]:
    """Return (version to build the preview from, whether last_version_saved must be repointed)."""
    solution_id = str(solution_raw["_id"])
    last_saved = str(solution_raw.get("last_version_saved", ""))

    if ObjectId.is_valid(last_saved):
        version_raw = await db["versions"].find_one({"_id": ObjectId(last_saved), "solution_id": solution_id})
        if version_raw is not None:
            return version_raw, False

    # Same order as VersionRepositoryImpl.get_by_solution_id, used by delete_version.
    fallback = await db["versions"].find_one({"solution_id": solution_id})
    return fallback, fallback is not None


async def backfill(db: AsyncIOMotorDatabase, dry_run: bool, force: bool) -> Summary:
    summary = Summary()
    query = {} if force else {"preview": {"$in": [None]}}
    cursor = db["solutions"].find(query, projection={"name": 1, "last_version_saved": 1})

    async for solution_raw in cursor:
        summary.scanned += 1
        version_raw, repointed = await find_source_version(db, solution_raw)
        plan = plan_solution(solution_raw, version_raw, repointed)

        label = f"{solution_raw['_id']} ({solution_raw.get('name', '?')})"
        print(f"[{plan.status:>10}] {label} {plan.detail}".rstrip())

        if plan.status == "failed":
            summary.failed += 1
            summary.failures.append(f"{label}: {plan.detail}")
            continue
        if plan.status == "repointed":
            summary.repointed += 1
        if plan.status == "no-version":
            summary.without_versions += 1

        if not dry_run and plan.changes:
            await db["solutions"].update_one({"_id": solution_raw["_id"]}, {"$set": plan.changes})
        summary.updated += 1

    return summary


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="print what would change without writing")
    parser.add_argument("--force", action="store_true", help="rebuild previews that already exist")
    args = parser.parse_args()

    os.chdir(ROOT)  # settings read .env relative to the working directory
    from config.settings import settings

    client = AsyncIOMotorClient(settings.database_url, serverSelectionTimeoutMS=5000)
    try:
        summary = await backfill(client[DB_NAME], dry_run=args.dry_run, force=args.force)
    finally:
        client.close()

    verb = "would update" if args.dry_run else "updated"
    print()
    print(f"Scanned {summary.scanned} solution(s); {verb} {summary.updated}.")
    print(f"  repointed to an existing version: {summary.repointed}")
    print(f"  without any version (empty preview): {summary.without_versions}")
    print(f"  failed (left untouched): {summary.failed}")
    for failure in summary.failures:
        print(f"    - {failure}")
    return 1 if summary.failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
