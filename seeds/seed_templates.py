"""Seed the ``templates`` collection from ``seeds/templates/*.json`` (S2 + S13).

Each JSON is one template, named after its public slug (``ecommerce.json`` →
``ecommerce``). The script validates every file through ``TemplateMapper`` (the
domain ``TemplateEntity`` rules) before writing anything, computes the preview of
every version with the same builder a project uses when it saves a version, and
then upserts each template by slug: ``updated_at`` is refreshed on every run
while ``created_at`` is written only on insert, so running it N times leaves the
same result.

A version's preview is never authored: the seed always computes it, so any
``preview`` present in a JSON is ignored and overwritten.

Usage (from backend-qolqa, venv active):
    python -m seeds.seed_templates --dry-run   # print what would be created/updated
    python -m seeds.seed_templates             # write the changes
"""
import argparse
import asyncio
import json
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from domain.entities.TemplateEntity import TemplateEntity
from domain.repositories.template.repo import ITemplateRepository
from domain.services.template_views import build_preview
from infra.persistence.mappers import TemplateMapper

DEFAULT_TEMPLATES_DIR = Path(__file__).resolve().parent / 'templates'


class SeedError(Exception):
    """A seed file is unusable, so the run stops before writing anything."""


@dataclass(frozen=True)
class SeedOutcome:
    """What the run did, or — under ``--dry-run`` — what it would have done."""

    created: tuple[str, ...]
    updated: tuple[str, ...]
    dry_run: bool


def load_templates(templates_dir: Path | None = None) -> list[TemplateEntity]:
    """Read, validate and complete every JSON file of the directory.

    Nothing is returned when any file is invalid: every problem is collected
    and raised together, so one run shows the whole broken set. Each version of
    a valid file leaves with its computed ``preview`` (S13).
    """
    directory = DEFAULT_TEMPLATES_DIR if templates_dir is None else templates_dir
    if not directory.is_dir():
        raise SeedError(f'{directory}: template directory not found')

    paths = sorted(directory.glob('*.json'))
    if not paths:
        raise SeedError(f'{directory}: no *.json template files found')

    templates: list[TemplateEntity] = []
    problems: list[str] = []

    for path in paths:
        try:
            raw = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, json.JSONDecodeError) as exc:
            problems.append(f'{path.name}: cannot be read ({exc})')
            continue

        try:
            entity = TemplateMapper.from_dict(raw)
        except ValueError as exc:
            problems.append(f'{path.name}: {exc}')
            continue

        if entity.slug != path.stem:
            problems.append(
                f"{path.name}: slug '{entity.slug}' must match the file name "
                f"('{path.stem}.json')"
            )
            continue

        # S13: the preview of every version is computed here, with the same
        # function that builds a project's thumbnail when a version is saved. A
        # hand-written ``preview`` in the JSON is never read, so this always
        # overwrites it.
        for version in entity.versions:
            version.preview = build_preview(version.submodels)

        templates.append(entity)

    if problems:
        details = '\n'.join(f'  - {problem}' for problem in problems)
        raise SeedError(f'invalid template files:\n{details}')

    return templates


async def run(
    *,
    dry_run: bool = False,
    templates_dir: Path | None = None,
    repository: ITemplateRepository | None = None,
    out: Callable[[str], None] = print,
) -> SeedOutcome:
    """Validate every file, then upsert each template by slug.

    ``repository`` is injected by the tests. The CLI leaves it None, so the
    Motor client is built from the app settings here and always closed before
    returning — successful or not.
    """
    templates = load_templates(templates_dir)

    client = None
    if repository is None:
        from config.mongo import database, motor_client
        from infra.persistence.repositories import TemplateRepositoryImpl

        repository = TemplateRepositoryImpl(database)
        client = motor_client

    created: list[str] = []
    updated: list[str] = []
    try:
        for entity in templates:
            if dry_run:
                exists = await repository.get_by_slug(entity.slug) is not None
                action = 'would update' if exists else 'would create'
                (updated if exists else created).append(entity.slug)
            else:
                inserted = await repository.upsert_by_slug(entity)
                action = 'create' if inserted else 'update'
                (created if inserted else updated).append(entity.slug)

            out(
                f"{'[dry-run] ' if dry_run else ''}{action} {entity.slug} "
                f'"{entity.name}" (versions: {len(entity.versions)}, '
                f'queries: {len(entity.queries)})'
            )

        if dry_run:
            out(
                f'Summary: {len(created)} would be created, {len(updated)} '
                'would be updated, nothing written.'
            )
        else:
            out(f'Summary: {len(created)} created, {len(updated)} updated.')

        return SeedOutcome(
            created=tuple(created),
            updated=tuple(updated),
            dry_run=dry_run,
        )
    finally:
        if client is not None:
            client.close()


def main(argv: list[str] | None = None) -> int:
    """CLI entry point: 0 on success, 1 when a seed file is invalid."""
    parser = argparse.ArgumentParser(
        prog='python -m seeds.seed_templates',
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        '--dry-run',
        action='store_true',
        help='print what would be created/updated without writing',
    )
    args = parser.parse_args(argv)

    try:
        asyncio.run(run(dry_run=args.dry_run))
    except SeedError as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 1

    return 0


if __name__ == '__main__':
    raise SystemExit(main())
