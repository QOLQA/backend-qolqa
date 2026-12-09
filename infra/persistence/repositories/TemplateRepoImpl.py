from datetime import UTC, datetime

from motor.motor_asyncio import AsyncIOMotorDatabase

from domain.entities.TemplateEntity import TemplateEntity, TemplateSummary
from domain.repositories.template.repo import ITemplateRepository

from ..mappers import TemplateMapper


class TemplateRepositoryImpl(ITemplateRepository):
    """MongoDB implementation of ITemplateRepository.

    All DB operations use TemplateMapper — zero inline mapping.
    Templates are global and addressed by their unique slug.
    """

    def __init__(self, database: AsyncIOMotorDatabase) -> None:
        self.collection = database['templates']

    # ------------------------------------------------------------------ #
    # Read                                                                 #
    # ------------------------------------------------------------------ #

    async def list_active_summaries(self) -> list[TemplateSummary]:
        """Summaries of the active templates ordered by ``order``.

        The counters are computed by MongoDB ($size): full versions/queries are
        never loaded nor returned, and ``_id`` is projected away.
        """
        cursor = self.collection.aggregate(
            [
                {'$match': {'is_active': True}},
                # ``order`` is not unique: the slug keeps the listing stable
                # between runs instead of leaving ties to the server.
                {'$sort': {'order': 1, 'slug': 1}},
                {
                    '$project': {
                        '_id': 0,
                        'slug': 1,
                        'name': 1,
                        'description': 1,
                        'versions_count': {'$size': {'$ifNull': ['$versions', []]}},
                        'queries_count': {'$size': {'$ifNull': ['$queries', []]}},
                    }
                },
            ]
        )
        raws = await cursor.to_list(length=None)
        return [TemplateMapper.to_summary(raw) for raw in raws]

    async def get_active_by_slug(self, slug: str) -> TemplateEntity | None:
        """Return the active template with ``slug`` (inactive ones are ignored)."""
        raw = await self.collection.find_one({'slug': slug, 'is_active': True})

        if raw is None:
            return None

        return TemplateMapper.to_entity(raw)

    async def get_by_slug(self, slug: str) -> TemplateEntity | None:
        """Return the stored template with ``slug``, active or not.

        The public API only reads active templates (``get_active_by_slug``); the
        seed needs the inactive ones too to report create-vs-update under
        ``--dry-run`` without guessing.
        """
        raw = await self.collection.find_one({'slug': slug})

        if raw is None:
            return None

        return TemplateMapper.to_entity(raw)

    # ------------------------------------------------------------------ #
    # Write                                                                #
    # ------------------------------------------------------------------ #

    async def upsert_by_slug(self, entity: TemplateEntity) -> bool:
        """Insert or update the template by slug. True when it was inserted.

        Idempotent by design: ``updated_at`` is refreshed on every run while
        ``created_at`` is written only on insert.
        """
        now = datetime.now(UTC)
        doc = TemplateMapper.to_persistence(entity)

        # created_at is set exclusively through $setOnInsert below.
        doc.pop('created_at', None)
        doc['updated_at'] = now

        result = await self.collection.update_one(
            {'slug': entity.slug},
            {
                '$set': doc,
                '$setOnInsert': {'created_at': entity.created_at or now},
            },
            upsert=True,
        )

        return result.upserted_id is not None
