"""Seed script for the ``templates`` collection (S2 + S6.6 + S13).

The seed reads one JSON per template, validates every file through the domain
model before writing anything, computes the preview of every version (the same
builder a project uses when a version is saved) and upserts by slug
(``updated_at`` always, ``created_at`` only on insert). These tests drive the
core with an in-memory repository — never Motor — and pin the CLI behaviour:
exit codes, ``--dry-run`` writes nothing, and the DB client always closes.
"""
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from bson import ObjectId

import seeds.seed_templates as seed
from domain.entities.TemplateEntity import TemplateEntity, TemplateSummary
from domain.repositories.template.repo import ITemplateRepository
from domain.services.template_views import build_preview
from infra.persistence.mappers import TemplateMapper

BASE_TIME = datetime(2026, 1, 1, tzinfo=UTC)


class FakeTemplateRepository(ITemplateRepository):
    """In-memory implementation of the port the seed depends on."""

    def __init__(self) -> None:
        self.templates: dict[str, TemplateEntity] = {}
        self.writes: list[str] = []
        self._ticks = 0

    def _now(self) -> datetime:
        self._ticks += 1
        return BASE_TIME + timedelta(minutes=self._ticks)

    async def list_active_summaries(self) -> list[TemplateSummary]:
        return [
            TemplateSummary(
                slug=entity.slug,
                name=entity.name,
                description=entity.description,
                versions_count=len(entity.versions),
                queries_count=len(entity.queries),
            )
            for entity in self.templates.values()
            if entity.is_active
        ]

    async def get_active_by_slug(self, slug: str) -> TemplateEntity | None:
        entity = self.templates.get(slug)
        return entity if entity is not None and entity.is_active else None

    async def get_by_slug(self, slug: str) -> TemplateEntity | None:
        return self.templates.get(slug)

    async def upsert_by_slug(self, entity: TemplateEntity) -> bool:
        """Mirror the real repository: created_at on insert, updated_at always."""
        self.writes.append(entity.slug)
        inserted = entity.slug not in self.templates
        now = self._now()
        if inserted:
            entity.created_at = now
        else:
            # ``$setOnInsert``: the stored timestamp survives every later run.
            entity.created_at = self.templates[entity.slug].created_at
        entity.updated_at = now
        self.templates[entity.slug] = entity
        return inserted


def minimal_template(slug: str = 'ecommerce', *, order: int = 1) -> dict:
    """The smallest valid template: two versions plus one query."""
    return {
        'slug': slug,
        'name': f'{slug} name',
        'description': f'{slug} description',
        'order': order,
        'is_active': True,
        'versions': [
            {
                'description': 'project v1.0',
                'purpose': 'Normalizada: referencias entre colecciones',
                'submodels': [
                    {
                        'nodes': [
                            {
                                'id': f'{slug}-customers',
                                'name': 'customers',
                                'type': 'entity',
                                'position': {'x': 10.0, 'y': 20.0},
                                'cols': [{'id': f'{slug}-customers-id', 'name': 'id', 'type': 'PK'}],
                                'nested_nodes': [],
                            },
                            {
                                'id': f'{slug}-orders',
                                'name': 'orders',
                                'type': 'entity',
                                'position': {'x': 200.0, 'y': 20.0},
                                'cols': [
                                    {'id': f'{slug}-orders-id', 'name': 'id', 'type': 'PK'},
                                    {'id': f'{slug}-orders-customer', 'name': 'customer_id', 'type': 'ref'},
                                ],
                                'nested_nodes': [],
                            },
                        ],
                        'edges': [
                            {
                                'id': f'{slug}-edge-orders-customers',
                                'source': f'{slug}-orders',
                                'target': f'{slug}-customers',
                                'cardinality': '1 ... N',
                            }
                        ],
                    }
                ],
            },
            {
                'description': 'project v2.0',
                'purpose': 'Desnormalizada: documentos embebidos',
                'submodels': [
                    {
                        'nodes': [
                            {
                                'id': f'{slug}-orders-embedded',
                                'name': 'orders',
                                'type': 'entity',
                                'position': {'x': 10.0, 'y': 20.0},
                                'cols': [{'id': f'{slug}-orders-embedded-id', 'name': 'id', 'type': 'PK'}],
                                'nested_nodes': [
                                    {
                                        'id': f'{slug}-orders-items',
                                        'name': 'items',
                                        'cols': [{'id': f'{slug}-orders-items-name', 'name': 'product_name', 'type': 'string'}],
                                        'nested_nodes': [],
                                        'cardinality': '1 ... N',
                                    }
                                ],
                            }
                        ],
                        'edges': [],
                    }
                ],
            },
        ],
        'queries': [
            {
                'full_query': 'db.orders.find({})',
                'collections': ['orders'],
                'highlighted_words': ['orders'],
            }
        ],
    }


def write_template(directory: Path, name: str, raw: object) -> Path:
    path = directory / f'{name}.json'
    path.write_text(json.dumps(raw), encoding='utf-8')
    return path


@pytest.fixture
def templates_dir(tmp_path: Path) -> Path:
    directory = tmp_path / 'templates'
    directory.mkdir()
    return directory


@pytest.fixture
def repository() -> FakeTemplateRepository:
    return FakeTemplateRepository()


@pytest.fixture
def fake_mongo(monkeypatch):
    """Replace the Motor client/database the CLI would build from the settings."""
    collection = AsyncMock()
    collection.find_one = AsyncMock(return_value=None)
    collection.update_one = AsyncMock(return_value=SimpleNamespace(upserted_id=ObjectId()))
    database = MagicMock()
    database.__getitem__ = MagicMock(return_value=collection)
    client = MagicMock()

    import config.mongo as mongo_module

    monkeypatch.setattr(mongo_module, 'database', database)
    monkeypatch.setattr(mongo_module, 'motor_client', client)
    return collection, client


@pytest.mark.unit
class TestSeedWrites:
    """Every valid file is validated first and then upserted by slug."""

    async def test_first_run_creates_every_template(self, templates_dir, repository):
        write_template(templates_dir, 'ecommerce', minimal_template('ecommerce'))
        write_template(templates_dir, 'travel-agency', minimal_template('travel-agency', order=2))
        lines = []

        outcome = await seed.run(templates_dir=templates_dir, repository=repository, out=lines.append)

        assert outcome.created == ('ecommerce', 'travel-agency')
        assert outcome.updated == ()
        assert sorted(repository.templates) == ['ecommerce', 'travel-agency']
        assert lines == [
            'create ecommerce "ecommerce name" (versions: 2, queries: 1)',
            'create travel-agency "travel-agency name" (versions: 2, queries: 1)',
            'Summary: 2 created, 0 updated.',
        ]

    async def test_second_run_updates_without_duplicates(self, templates_dir, repository):
        write_template(templates_dir, 'ecommerce', minimal_template('ecommerce'))
        await seed.run(templates_dir=templates_dir, repository=repository, out=lambda line: None)
        created_at = repository.templates['ecommerce'].created_at

        lines = []
        outcome = await seed.run(templates_dir=templates_dir, repository=repository, out=lines.append)

        assert outcome.created == ()
        assert outcome.updated == ('ecommerce',)
        assert list(repository.templates) == ['ecommerce']
        assert repository.writes == ['ecommerce', 'ecommerce']
        assert repository.templates['ecommerce'].created_at == created_at
        assert repository.templates['ecommerce'].updated_at > created_at
        assert lines == [
            'update ecommerce "ecommerce name" (versions: 2, queries: 1)',
            'Summary: 0 created, 1 updated.',
        ]


@pytest.mark.unit
class TestSeedPreviews:
    """S13: every stored version carries the preview the seed computed for it."""

    async def test_stores_the_computed_preview_of_every_version(self, templates_dir, repository):
        write_template(templates_dir, 'ecommerce', minimal_template('ecommerce'))

        await seed.run(templates_dir=templates_dir, repository=repository, out=lambda line: None)

        versions = repository.templates['ecommerce'].versions
        assert [version.preview is not None for version in versions] == [True, True]
        for version in versions:
            assert version.preview == build_preview(version.submodels)

        first, second = versions
        assert first.preview.to_dict() == {
            'nodes': [
                {
                    'id': 'ecommerce-customers',
                    'x': 10.0,
                    'y': 20.0,
                    'submodel': 0,
                    'cols': 1,
                    'nested_rows': 0,
                },
                {
                    'id': 'ecommerce-orders',
                    'x': 200.0,
                    'y': 20.0,
                    'submodel': 0,
                    'cols': 2,
                    'nested_rows': 0,
                },
            ],
            'edges': [{'source': 'ecommerce-orders', 'target': 'ecommerce-customers'}],
            'total_nodes': 2,
        }
        # The embedded document counts as a header row plus its own column.
        assert second.preview.to_dict() == {
            'nodes': [
                {
                    'id': 'ecommerce-orders-embedded',
                    'x': 10.0,
                    'y': 20.0,
                    'submodel': 0,
                    'cols': 1,
                    'nested_rows': 2,
                }
            ],
            'edges': [],
            'total_nodes': 1,
        }

    async def test_the_stored_document_carries_the_preview(self, templates_dir, repository):
        write_template(templates_dir, 'ecommerce', minimal_template('ecommerce'))

        await seed.run(templates_dir=templates_dir, repository=repository, out=lambda line: None)

        persisted = TemplateMapper.to_persistence(repository.templates['ecommerce'])

        assert [version['preview'] for version in persisted['versions']] == [
            version.preview.to_dict() for version in repository.templates['ecommerce'].versions
        ]

    async def test_a_hand_written_preview_is_ignored_and_overwritten(self, templates_dir, repository):
        raw = minimal_template('ecommerce')
        raw['versions'][0]['preview'] = {'nodes': [], 'edges': [], 'total_nodes': 99}
        write_template(templates_dir, 'ecommerce', raw)

        await seed.run(templates_dir=templates_dir, repository=repository, out=lambda line: None)

        first = repository.templates['ecommerce'].versions[0]
        assert first.preview == build_preview(first.submodels)
        assert first.preview.total_nodes == 2

    async def test_a_second_run_recomputes_the_same_previews(self, templates_dir, repository):
        write_template(templates_dir, 'ecommerce', minimal_template('ecommerce'))
        await seed.run(templates_dir=templates_dir, repository=repository, out=lambda line: None)
        first_run = [version.preview for version in repository.templates['ecommerce'].versions]

        await seed.run(templates_dir=templates_dir, repository=repository, out=lambda line: None)

        assert [version.preview for version in repository.templates['ecommerce'].versions] == first_run


@pytest.mark.unit
class TestSeedValidation:
    """One invalid file aborts the run before a single write (S2, S6.6)."""

    async def test_invalid_file_among_valid_ones_writes_nothing(self, templates_dir):
        write_template(templates_dir, 'ecommerce', minimal_template('ecommerce'))
        write_template(templates_dir, 'blog-cms', {**minimal_template('blog-cms'), 'name': '   '})
        repository = AsyncMock()

        with pytest.raises(seed.SeedError, match=r'blog-cms\.json: Template name cannot be empty'):
            await seed.run(templates_dir=templates_dir, repository=repository, out=lambda line: None)

        repository.upsert_by_slug.assert_not_called()
        repository.get_by_slug.assert_not_called()

    async def test_malformed_node_names_the_file_and_the_path(self, templates_dir):
        raw = minimal_template('ecommerce')
        del raw['versions'][0]['submodels'][0]['nodes'][1]['name']
        write_template(templates_dir, 'ecommerce', raw)

        with pytest.raises(seed.SeedError) as excinfo:
            await seed.run(templates_dir=templates_dir, repository=AsyncMock(), out=lambda line: None)

        message = str(excinfo.value)
        assert 'ecommerce.json' in message
        assert 'versions[0].submodels[0].nodes[1]' in message
        assert "missing required field 'name'" in message

    async def test_invalid_json_names_the_file(self, templates_dir):
        (templates_dir / 'ecommerce.json').write_text('{not json', encoding='utf-8')

        with pytest.raises(seed.SeedError, match=r'ecommerce\.json: cannot be read'):
            await seed.run(templates_dir=templates_dir, repository=AsyncMock(), out=lambda line: None)

    async def test_slug_must_match_the_file_name(self, templates_dir):
        write_template(templates_dir, 'other', minimal_template('ecommerce'))

        with pytest.raises(seed.SeedError, match=r"other\.json: slug 'ecommerce' must match the file name"):
            await seed.run(templates_dir=templates_dir, repository=AsyncMock(), out=lambda line: None)

    async def test_fails_when_there_are_no_template_files(self, templates_dir):
        with pytest.raises(seed.SeedError, match=r'no \*\.json template files found'):
            await seed.run(templates_dir=templates_dir, repository=AsyncMock(), out=lambda line: None)

    async def test_fails_when_the_directory_is_missing(self, tmp_path):
        with pytest.raises(seed.SeedError, match='template directory not found'):
            await seed.run(templates_dir=tmp_path / 'nope', repository=AsyncMock(), out=lambda line: None)


@pytest.mark.unit
class TestSeedDryRun:
    """``--dry-run`` reports the planned actions and writes nothing."""

    async def test_reports_creates_and_updates_without_writing(self, templates_dir, repository):
        write_template(templates_dir, 'ecommerce', minimal_template('ecommerce'))
        await seed.run(templates_dir=templates_dir, repository=repository, out=lambda line: None)
        write_template(templates_dir, 'travel-agency', minimal_template('travel-agency', order=2))
        repository.writes.clear()

        lines = []
        outcome = await seed.run(
            dry_run=True,
            templates_dir=templates_dir,
            repository=repository,
            out=lines.append,
        )

        assert repository.writes == []
        assert list(repository.templates) == ['ecommerce']
        assert outcome.created == ('travel-agency',)
        assert outcome.updated == ('ecommerce',)
        assert lines == [
            '[dry-run] would update ecommerce "ecommerce name" (versions: 2, queries: 1)',
            '[dry-run] would create travel-agency "travel-agency name" (versions: 2, queries: 1)',
            'Summary: 1 would be created, 1 would be updated, nothing written.',
        ]

    async def test_a_deactivated_template_is_reported_as_an_update(self, templates_dir, repository):
        """A template hidden with ``is_active: false`` still exists: it is updated."""
        raw = minimal_template('ecommerce')
        raw['is_active'] = False
        write_template(templates_dir, 'ecommerce', raw)
        await seed.run(templates_dir=templates_dir, repository=repository, out=lambda line: None)

        outcome = await seed.run(
            dry_run=True,
            templates_dir=templates_dir,
            repository=repository,
            out=lambda line: None,
        )

        assert outcome.updated == ('ecommerce',)
        assert outcome.created == ()


@pytest.mark.unit
class TestSeedClientLifecycle:
    """The CLI builds the Motor client from the settings and always closes it."""

    async def test_closes_the_client_after_a_successful_run(self, templates_dir, fake_mongo):
        collection, client = fake_mongo
        write_template(templates_dir, 'ecommerce', minimal_template('ecommerce'))

        outcome = await seed.run(templates_dir=templates_dir)

        assert outcome.created == ('ecommerce',)
        client.close.assert_called_once_with()
        collection.update_one.assert_awaited_once()

    async def test_closes_the_client_when_a_write_fails(self, templates_dir, fake_mongo):
        collection, client = fake_mongo
        collection.update_one.side_effect = RuntimeError('mongo is down')
        write_template(templates_dir, 'ecommerce', minimal_template('ecommerce'))

        with pytest.raises(RuntimeError, match='mongo is down'):
            await seed.run(templates_dir=templates_dir)

        client.close.assert_called_once_with()


@pytest.mark.unit
class TestSeedCli:
    """``python -m seeds.seed_templates`` exit codes."""

    def test_returns_zero_after_a_successful_seed(self, templates_dir, fake_mongo, monkeypatch):
        collection, client = fake_mongo
        monkeypatch.setattr(seed, 'DEFAULT_TEMPLATES_DIR', templates_dir)
        write_template(templates_dir, 'ecommerce', minimal_template('ecommerce'))

        assert seed.main([]) == 0

        collection.update_one.assert_awaited_once()
        client.close.assert_called_once_with()

    def test_returns_zero_on_a_dry_run_without_writing(self, templates_dir, fake_mongo, monkeypatch):
        collection, _ = fake_mongo
        monkeypatch.setattr(seed, 'DEFAULT_TEMPLATES_DIR', templates_dir)
        write_template(templates_dir, 'ecommerce', minimal_template('ecommerce'))

        assert seed.main(['--dry-run']) == 0

        collection.update_one.assert_not_called()

    def test_returns_one_and_reports_the_file_when_one_is_invalid(
        self, templates_dir, fake_mongo, monkeypatch, capsys
    ):
        collection, client = fake_mongo
        monkeypatch.setattr(seed, 'DEFAULT_TEMPLATES_DIR', templates_dir)
        write_template(templates_dir, 'ecommerce', {**minimal_template('ecommerce'), 'slug': 'Ecommerce'})

        assert seed.main([]) == 1

        captured = capsys.readouterr()
        assert 'ecommerce.json' in captured.err
        assert 'Slug must match the format' in captured.err
        collection.update_one.assert_not_called()
        # Nothing was opened, so nothing has to be closed.
        client.close.assert_not_called()
