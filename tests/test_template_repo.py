"""TemplateRepositoryImpl tests (S1 + S6).

The listing endpoint must never load full versions/queries: the repository
computes the counters inside a MongoDB aggregation. Reads must ignore inactive
templates, and the seed upsert must be idempotent per slug: ``updated_at`` is
refreshed on every run while ``created_at`` is written only on insert.
"""
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from bson import ObjectId

from domain.entities.TemplateEntity import (
    TemplateEntity,
    TemplateQuery,
    TemplateSummary,
    TemplateVersion,
)
from domain.entities.VersionEntity import Edge, Node, Position, Submodel
from domain.repositories.template.repo import ITemplateRepository
from infra.persistence.repositories import TemplateRepositoryImpl

CREATED_AT = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)


def template_entity(created_at: datetime | None = None) -> TemplateEntity:
    """A valid template; ``created_at`` simulates an already stored document."""
    submodel = Submodel(
        nodes=[
            Node(
                id="node-orders",
                name="orders",
                type="entity",
                position=Position(x=1.0, y=2.0),
                cols=[],
            )
        ],
        edges=[Edge(id="edge-1", source="node-orders", target="node-orders")],
    )
    entity = TemplateEntity.create(
        slug="ecommerce",
        name="E-commerce simple",
        description="Productos, clientes, pedidos y pagos",
        versions=[
            TemplateVersion(
                description="project v1.0",
                purpose="Normalizada: referencias entre colecciones",
                submodels=[submodel],
            ),
            TemplateVersion(
                description="project v2.0",
                purpose="Desnormalizada: documentos embebidos",
                submodels=[submodel],
            ),
        ],
        queries=[
            TemplateQuery(
                full_query="db.orders.find({})",
                collections=["orders"],
                highlighted_words=["orders"],
            )
        ],
        order=1,
    )
    entity.created_at = created_at
    return entity


def raw_template(**extra) -> dict:
    return {
        "_id": ObjectId(),
        "slug": "ecommerce",
        "name": "E-commerce simple",
        "description": "Productos, clientes, pedidos y pagos",
        "order": 1,
        "is_active": True,
        "versions": [{"description": "project v1.0", "submodels": []}],
        "queries": [{"full_query": "db.orders.find({})", "collections": [], "highlighted_words": []}],
        "created_at": CREATED_AT,
        "updated_at": CREATED_AT,
        **extra,
    }


def collection(db: MagicMock) -> AsyncMock:
    return db["templates"]


def mock_db(mock_collection: AsyncMock) -> MagicMock:
    db = MagicMock()
    db.__getitem__ = MagicMock(return_value=mock_collection)
    return db


def repo_for(mock_collection: AsyncMock) -> tuple[TemplateRepositoryImpl, MagicMock]:
    db = mock_db(mock_collection)
    return TemplateRepositoryImpl(db), db


@pytest.mark.unit
class TestTemplateIndexes:
    """The app lifespan creates the templates indexes (S1)."""

    @pytest.mark.asyncio
    async def test_lifespan_creates_the_slug_and_listing_indexes(self, monkeypatch):
        import main as main_module

        users = AsyncMock()
        solutions = AsyncMock()
        templates = AsyncMock()
        collections = {"users": users, "solutions": solutions, "templates": templates}

        database = MagicMock()
        database.users = users
        database.solutions = solutions
        database.templates = templates
        database.__getitem__ = MagicMock(side_effect=collections.__getitem__)
        client = MagicMock()
        client.__getitem__ = MagicMock(return_value=database)

        monkeypatch.setattr(main_module, "motor_client", client)

        async with main_module.lifespan(main_module.app):
            pass

        templates.create_index.assert_any_call("slug", unique=True, name="slug_1")
        templates.create_index.assert_any_call(
            [("is_active", 1), ("order", 1)], name="is_active_1_order_1"
        )
        # Neighbours keep their indexes: the templates change adds, never replaces.
        users.create_index.assert_any_call("username", unique=True, name="username_1")
        solutions.create_index.assert_any_call("user_id", name="user_id_1")


@pytest.mark.unit
class TestTemplateRepositoryListActiveSummaries:
    """``list_active_summaries`` projects counters in the database."""

    @pytest.mark.asyncio
    async def test_aggregates_only_active_templates_ordered_with_counters(self):
        mock_collection = AsyncMock()
        cursor = MagicMock()
        cursor.to_list = AsyncMock(
            return_value=[
                {
                    "slug": "ecommerce",
                    "name": "E-commerce simple",
                    "description": "Productos, clientes, pedidos y pagos",
                    "versions_count": 2,
                    "queries_count": 6,
                },
                {
                    "slug": "travel-agency",
                    "name": "Agencia de turismo",
                    "description": "Paquetes, destinos, reservas y clientes",
                    "versions_count": 2,
                    "queries_count": 5,
                },
            ]
        )
        mock_collection.aggregate = MagicMock(return_value=cursor)

        repo, db = repo_for(mock_collection)

        summaries = await repo.list_active_summaries()

        assert summaries == [
            TemplateSummary(
                slug="ecommerce",
                name="E-commerce simple",
                description="Productos, clientes, pedidos y pagos",
                versions_count=2,
                queries_count=6,
            ),
            TemplateSummary(
                slug="travel-agency",
                name="Agencia de turismo",
                description="Paquetes, destinos, reservas y clientes",
                versions_count=2,
                queries_count=5,
            ),
        ]
        db.__getitem__.assert_any_call("templates")
        cursor.to_list.assert_awaited_once_with(length=None)

    @pytest.mark.asyncio
    async def test_pipeline_filters_sorts_and_projects_counts_without_heavy_fields(self):
        mock_collection = AsyncMock()
        cursor = MagicMock()
        cursor.to_list = AsyncMock(return_value=[])
        mock_collection.aggregate = MagicMock(return_value=cursor)

        repo, _ = repo_for(mock_collection)

        await repo.list_active_summaries()

        pipeline = mock_collection.aggregate.call_args.args[0]

        assert pipeline[0] == {"$match": {"is_active": True}}
        # ``order`` alone is not unique: the slug keeps the listing deterministic.
        assert pipeline[1] == {"$sort": {"order": 1, "slug": 1}}

        project = pipeline[2]["$project"]
        assert project["_id"] == 0
        assert project["slug"] == 1
        assert project["name"] == 1
        assert project["description"] == 1
        assert project["versions_count"] == {"$size": {"$ifNull": ["$versions", []]}}
        assert project["queries_count"] == {"$size": {"$ifNull": ["$queries", []]}}
        # The heavy fields are counted, never returned.
        assert "versions" not in project
        assert "queries" not in project

    @pytest.mark.asyncio
    async def test_returns_an_empty_list_when_there_are_no_templates(self):
        mock_collection = AsyncMock()
        cursor = MagicMock()
        cursor.to_list = AsyncMock(return_value=[])
        mock_collection.aggregate = MagicMock(return_value=cursor)

        repo, _ = repo_for(mock_collection)

        assert await repo.list_active_summaries() == []


@pytest.mark.unit
class TestTemplateRepositoryGetActiveBySlug:
    """A template is public only while it is active."""

    @pytest.mark.asyncio
    async def test_returns_the_entity_for_an_active_slug(self):
        mock_collection = AsyncMock()
        mock_collection.find_one = AsyncMock(return_value=raw_template())

        repo, _ = repo_for(mock_collection)

        entity = await repo.get_active_by_slug("ecommerce")

        mock_collection.find_one.assert_awaited_once_with({"slug": "ecommerce", "is_active": True})
        assert isinstance(entity, TemplateEntity)
        assert entity.slug == "ecommerce"
        assert entity.is_active is True
        assert entity.versions[0].description == "project v1.0"

    @pytest.mark.asyncio
    async def test_returns_none_for_an_inactive_or_missing_slug(self):
        mock_collection = AsyncMock()
        mock_collection.find_one = AsyncMock(return_value=None)

        repo, _ = repo_for(mock_collection)

        assert await repo.get_active_by_slug("ecommerce") is None
        # Inactive templates are filtered by the query itself, never in Python.
        mock_collection.find_one.assert_awaited_once_with({"slug": "ecommerce", "is_active": True})


@pytest.mark.unit
class TestTemplateRepositoryPort:
    """The port owns every read the app needs, including the seed's."""

    def test_declares_the_inactive_aware_read(self):
        assert "get_by_slug" in ITemplateRepository.__abstractmethods__

    def test_the_mongo_implementation_satisfies_the_port(self):
        repo, _ = repo_for(AsyncMock())

        assert isinstance(repo, ITemplateRepository)


@pytest.mark.unit
class TestTemplateRepositoryGetBySlug:
    """The seed reports create-vs-update from the stored document, active or not."""

    @pytest.mark.asyncio
    async def test_returns_the_template_even_when_it_is_inactive(self):
        mock_collection = AsyncMock()
        mock_collection.find_one = AsyncMock(return_value=raw_template(is_active=False))

        repo, _ = repo_for(mock_collection)

        entity = await repo.get_by_slug("ecommerce")

        mock_collection.find_one.assert_awaited_once_with({"slug": "ecommerce"})
        assert entity is not None
        assert entity.slug == "ecommerce"
        assert entity.is_active is False

    @pytest.mark.asyncio
    async def test_returns_none_for_a_missing_slug(self):
        mock_collection = AsyncMock()
        mock_collection.find_one = AsyncMock(return_value=None)

        repo, _ = repo_for(mock_collection)

        assert await repo.get_by_slug("ecommerce") is None


@pytest.mark.unit
class TestTemplateRepositoryUpsertBySlug:
    """``upsert_by_slug`` is the seed write path: idempotent per slug."""

    @pytest.mark.asyncio
    async def test_insert_sets_created_at_and_reports_it(self):
        mock_collection = AsyncMock()
        mock_collection.update_one = AsyncMock(return_value=SimpleNamespace(upserted_id=ObjectId()))

        repo, db = repo_for(mock_collection)

        inserted = await repo.upsert_by_slug(template_entity())

        assert inserted is True
        db.__getitem__.assert_any_call("templates")
        mock_collection.update_one.assert_awaited_once()

        args, kwargs = mock_collection.update_one.await_args
        assert args[0] == {"slug": "ecommerce"}
        assert kwargs["upsert"] is True

        update = args[1]
        set_doc = update["$set"]
        assert set_doc["slug"] == "ecommerce"
        assert set_doc["name"] == "E-commerce simple"
        assert set_doc["description"] == "Productos, clientes, pedidos y pagos"
        assert set_doc["order"] == 1
        assert set_doc["is_active"] is True
        assert [v["description"] for v in set_doc["versions"]] == ["project v1.0", "project v2.0"]
        assert set_doc["queries"][0]["full_query"] == "db.orders.find({})"

        # created_at belongs exclusively to $setOnInsert; updated_at is refreshed always.
        assert "created_at" not in set_doc
        assert set_doc["updated_at"].tzinfo is not None
        assert isinstance(update["$setOnInsert"]["created_at"], datetime)

    @pytest.mark.asyncio
    async def test_persistence_doc_is_plain_bson_ready_data(self):
        """Typed dataclasses must be flattened before they reach MongoDB."""
        mock_collection = AsyncMock()
        mock_collection.update_one = AsyncMock(return_value=SimpleNamespace(upserted_id=ObjectId()))

        repo, _ = repo_for(mock_collection)

        await repo.upsert_by_slug(template_entity())

        args, _ = mock_collection.update_one.await_args
        node = args[1]["$set"]["versions"][0]["submodels"][0]["nodes"][0]

        assert node["position"] == {"x": 1.0, "y": 2.0}
        assert node["nested_nodes"] == []
        assert args[1]["$set"]["versions"][0]["submodels"][0]["edges"] == [
            {"id": "edge-1", "source": "node-orders", "target": "node-orders", "cardinality": "1 ... 1"}
        ]

    @pytest.mark.asyncio
    async def test_update_refreshes_updated_at_and_keeps_created_at(self):
        mock_collection = AsyncMock()
        mock_collection.update_one = AsyncMock(return_value=SimpleNamespace(upserted_id=None))

        repo, _ = repo_for(mock_collection)

        inserted = await repo.upsert_by_slug(template_entity(created_at=CREATED_AT))

        assert inserted is False

        args, _ = mock_collection.update_one.await_args
        update = args[1]
        assert "created_at" not in update["$set"]
        assert update["$setOnInsert"]["created_at"] == CREATED_AT
