"""Read models of the template detail (S14).

Plain frozen dataclasses: the use case returns these and the presentation layer
maps them to the HTTP contract, so nothing here depends on FastAPI or Pydantic.

The nested values reuse what the rest of the feature already defines instead of
copying it:

- ``TemplateTable`` is the domain read view of a version's tables (S12);
- ``SolutionPreview`` is the same thumbnail value object a project stores when a
  version is saved, so a template card and a project card are drawn from
  identical data.

``TemplateQueryResult`` deliberately has no ``highlighted_words``: S14 exposes
only ``full_query`` and ``collections``.
"""
from dataclasses import dataclass, field

from domain.entities.SolutionPreview import SolutionPreview
from domain.services.template_views import TemplateTable


@dataclass(frozen=True)
class TemplateQueryResult:
    """One query of the template, as the detail returns it."""

    full_query: str
    collections: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class TemplateVersionResult:
    """One version of the template, ready to be shown in the detail.

    ``name`` is the stored ``description`` (S14 renames it on the way out) and
    ``preview`` is the stored thumbnail; a legacy row without one gets the
    computed fallback, so the field is never missing.
    """

    name: str
    purpose: str
    tables: list[TemplateTable] = field(default_factory=list)
    preview: SolutionPreview = field(default_factory=SolutionPreview)


@dataclass(frozen=True)
class TemplateDetailResult:
    """The whole detail read model: counters plus both nested lists."""

    slug: str
    name: str
    description: str
    versions_count: int
    queries_count: int
    # Number of tables of the last version — the one a new project opens on.
    tables_count: int
    versions: list[TemplateVersionResult] = field(default_factory=list)
    queries: list[TemplateQueryResult] = field(default_factory=list)
