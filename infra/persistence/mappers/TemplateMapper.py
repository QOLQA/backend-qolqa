from domain.entities.TemplateEntity import (
    TemplateEntity,
    TemplateQuery,
    TemplateSummary,
    TemplateVersion,
)

from .submodel_codec import submodels_to_dict, submodels_to_entity


class TemplateMapper:
    """Stateless mapper between raw dicts, TemplateEntity, and the summary read model.

    The stored diagram graph is the same one ``VersionMapper`` handles and is
    rebuilt/flattened by ``submodel_codec``, so a template version can be cloned
    into a real version document without conversion; a test pins that shape.

    Two read entry points:

    - ``to_entity``: a MongoDB document, already validated when it was written.
    - ``from_dict``: a seed JSON file, validated through ``TemplateEntity.create``.
    """

    # ------------------------------------------------------------------ #
    # Read                                                                 #
    # ------------------------------------------------------------------ #

    @staticmethod
    def to_entity(raw: dict) -> TemplateEntity:
        """Convert a stored MongoDB dict to a domain TemplateEntity."""
        return TemplateEntity(
            slug=raw['slug'],
            name=raw['name'],
            description=raw['description'],
            versions=TemplateMapper._versions_to_entity(raw.get('versions')),
            queries=TemplateMapper._queries_to_entity(raw.get('queries')),
            order=raw.get('order', 0),
            is_active=raw.get('is_active', True),
            created_at=raw.get('created_at'),
            updated_at=raw.get('updated_at'),
        )

    @staticmethod
    def from_dict(raw: dict) -> TemplateEntity:
        """Build a TemplateEntity from a plain dict (seed JSON), validating it.

        Invalid content raises ``ValueError`` from ``TemplateEntity.create``, so
        the seed can fail before writing anything.
        """
        return TemplateEntity.create(
            slug=raw['slug'],
            name=raw['name'],
            description=raw['description'],
            versions=TemplateMapper._versions_to_entity(raw.get('versions')),
            queries=TemplateMapper._queries_to_entity(raw.get('queries')),
            order=raw.get('order', 0),
            is_active=raw.get('is_active', True),
        )

    @staticmethod
    def to_summary(raw: dict) -> TemplateSummary:
        """Convert an aggregation row (counters, no heavy fields) to a TemplateSummary."""
        return TemplateSummary(
            slug=raw['slug'],
            name=raw['name'],
            description=raw['description'],
            versions_count=int(raw.get('versions_count', 0)),
            queries_count=int(raw.get('queries_count', 0)),
        )

    # ------------------------------------------------------------------ #
    # Write                                                                #
    # ------------------------------------------------------------------ #

    @staticmethod
    def to_persistence(entity: TemplateEntity) -> dict:
        """Convert a domain TemplateEntity to a MongoDB-insertable/upsertable dict.

        No ``_id``: templates are addressed by their unique slug.
        """
        return {
            'slug': entity.slug,
            'name': entity.name,
            'description': entity.description,
            'order': entity.order,
            'is_active': entity.is_active,
            'versions': [
                {
                    'description': version.description,
                    'submodels': submodels_to_dict(version.submodels),
                }
                for version in entity.versions
            ],
            'queries': [
                {
                    'full_query': query.full_query,
                    'collections': list(query.collections),
                    'highlighted_words': list(query.highlighted_words),
                }
                for query in entity.queries
            ],
            'created_at': entity.created_at,
            'updated_at': entity.updated_at,
        }

    # ------------------------------------------------------------------ #
    # Raw → domain helpers                                                 #
    # ------------------------------------------------------------------ #

    @staticmethod
    def _versions_to_entity(raw_versions: list[dict] | None) -> list[TemplateVersion]:
        return [
            TemplateVersion(
                description=raw['description'],
                submodels=submodels_to_entity(raw.get('submodels')),
            )
            for raw in raw_versions or []
        ]

    @staticmethod
    def _queries_to_entity(raw_queries: list[dict] | None) -> list[TemplateQuery]:
        return [
            TemplateQuery(
                full_query=raw['full_query'],
                collections=list(raw.get('collections') or []),
                highlighted_words=list(raw.get('highlighted_words') or []),
            )
            for raw in raw_queries or []
        ]
