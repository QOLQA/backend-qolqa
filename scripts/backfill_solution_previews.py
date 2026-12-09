"""Compute the thumbnail preview of solutions saved before previews existed (#63).

For each solution it takes the version the project opens with
(`last_version_saved`, or its first version when that one is missing),
builds the preview from it and stores both on the solution.

Usage (from backend-qolqa, venv active):
    python scripts/backfill_solution_previews.py --dry-run   # show what would change
    python scripts/backfill_solution_previews.py             # only solutions without preview
    python scripts/backfill_solution_previews.py --all       # recompute every preview
"""
import argparse
import asyncio
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from domain.entities.SolutionPreview import SolutionPreview
from infra.persistence.mappers import VersionMapper


@dataclass(frozen=True)
class PlannedUpdate:
    solution_id: str
    name: str
    version_id: str
    preview: dict


def plan_update(solution: dict, versions: list[dict], recompute: bool) -> PlannedUpdate | None:
    """Decide the preview of one solution; None when nothing should change.

    ``versions`` are the raw documents of this solution, in storage order.
    """
    if not versions:
        return None
    if solution.get('preview') is not None and not recompute:
        return None

    by_id = {str(v['_id']): v for v in versions}
    target = by_id.get(str(solution.get('last_version_saved')), versions[0])
    preview = SolutionPreview.from_submodels(VersionMapper.to_entity(target).submodels).to_dict()

    if solution.get('preview') == preview and str(solution.get('last_version_saved')) == str(target['_id']):
        return None
    return PlannedUpdate(
        solution_id=str(solution['_id']),
        name=solution.get('name', ''),
        version_id=str(target['_id']),
        preview=preview,
    )


async def run(dry_run: bool, recompute: bool) -> int:
    from bson import ObjectId

    from config.mongo import motor_client

    database = motor_client['qolqa']
    try:
        solutions = await database['solutions'].find().to_list(length=None)
        versions = await database['versions'].find().to_list(length=None)

        versions_by_solution: dict[str, list[dict]] = {}
        for version in versions:
            versions_by_solution.setdefault(str(version.get('solution_id')), []).append(version)

        updated = 0
        for solution in solutions:
            plan = plan_update(solution, versions_by_solution.get(str(solution['_id']), []), recompute)
            if plan is None:
                continue
            print(
                f"{'[dry-run] ' if dry_run else ''}{plan.solution_id} \"{plan.name}\": "
                f"version {plan.version_id}, {len(plan.preview['nodes'])} tables, "
                f"{len(plan.preview['edges'])} relationships"
            )
            if not dry_run:
                await database['solutions'].update_one(
                    {'_id': ObjectId(plan.solution_id)},
                    {'$set': {'preview': plan.preview, 'last_version_saved': plan.version_id}},
                )
            updated += 1

        verb = 'would be updated' if dry_run else 'updated'
        print(f"\nSummary: {len(solutions)} solutions checked, {updated} {verb}.")
        return updated
    finally:
        motor_client.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--dry-run', action='store_true', help='print the changes without writing')
    parser.add_argument('--all', action='store_true', help='recompute previews that already exist')
    args = parser.parse_args()
    asyncio.run(run(dry_run=args.dry_run, recompute=args.all))


if __name__ == '__main__':
    main()
