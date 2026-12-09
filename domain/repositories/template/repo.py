from abc import ABC, abstractmethod

from domain.entities.TemplateEntity import TemplateEntity, TemplateSummary


class ITemplateRepository(ABC):
    """Template repository port (interface).

    Templates are global: they are looked up by their public slug, never by a
    MongoDB ``_id`` or by owner.
    """

    @abstractmethod
    async def list_active_summaries(self) -> list[TemplateSummary]:
        """Summaries of the active templates, ordered by ``order`` ascending.

        Only the counters are read: full versions/queries are never loaded.
        """
        ...

    @abstractmethod
    async def get_active_by_slug(self, slug: str) -> TemplateEntity | None:
        """Return the active template with ``slug``, or None when missing or inactive."""
        ...

    @abstractmethod
    async def get_by_slug(self, slug: str) -> TemplateEntity | None:
        """Return the stored template with ``slug``, active or not.

        The public API only reads active templates (``get_active_by_slug``); the
        seed also needs the inactive ones to report create-vs-update under
        ``--dry-run`` without guessing.
        """
        ...

    @abstractmethod
    async def upsert_by_slug(self, entity: TemplateEntity) -> bool:
        """Insert or update the template identified by its slug.

        ``updated_at`` is refreshed on every call; ``created_at`` is written only
        on insert. Returns True when the template was inserted.
        """
        ...
