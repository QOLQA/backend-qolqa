"""Detail of one active template (S14, tables/preview from S12).

The use case is the transport-free half of ``GET /templates/{slug}``:

1. validate the slug format (``^[a-z0-9-]+$``) → ``InvalidTemplateSlug`` (422);
2. read the active template by slug → ``Missing`` with the shared
   ``TEMPLATE_NOT_FOUND`` message (404) when it is missing or inactive;
3. transform it into a read model that never carries the parts S14 hides:
   ``submodels``, ``_id``, ``solution_id`` and ``highlighted_words`` are not
   copied at all, so they cannot leak through a serialized document.

The per-version views come from the domain transformations (``build_tables`` and
``build_preview``), which keeps this use case a sanitizer/orchestrator: the rules
that decide what a table or a thumbnail is live in the domain.

Both checks run before returning anything, so an invalid slug never reaches the
repository — a path parameter is validated here, not by a transport regex,
because the 422 body must be the domain error's message (S14), not the list
FastAPI builds for query/path validation errors.
"""
from application.dtos.template.queries import GetTemplateDetailQuery
from application.dtos.template.results import (
    TemplateDetailResult,
    TemplateQueryResult,
    TemplateVersionResult,
)
from domain.entities.TemplateEntity import SLUG_PATTERN, TemplateVersion
from domain.errors import TEMPLATE_NOT_FOUND, InvalidTemplateSlug, Missing
from domain.repositories.template.repo import ITemplateRepository
from domain.services.template_views import build_preview, build_tables


async def get_template_detail(
    repository: ITemplateRepository, command: GetTemplateDetailQuery
) -> TemplateDetailResult:
    """Return the detail read model of the active template ``command.slug``."""
    # ``fullmatch`` (not ``match``): the pattern must be anchored at the end too,
    # because ``$`` also matches before a trailing newline.
    if not SLUG_PATTERN.fullmatch(command.slug):
        raise InvalidTemplateSlug()

    template = await repository.get_active_by_slug(command.slug)
    if template is None:
        raise Missing(msg=TEMPLATE_NOT_FOUND)

    versions = [_version_view(version) for version in template.versions]

    return TemplateDetailResult(
        slug=template.slug,
        name=template.name,
        description=template.description,
        versions_count=len(template.versions),
        queries_count=len(template.queries),
        # S14: the last version is the one a new project opens on, so its table
        # count is what the card shows. No versions → no tables.
        tables_count=len(versions[-1].tables) if versions else 0,
        versions=versions,
        queries=[
            TemplateQueryResult(
                full_query=query.full_query,
                collections=list(query.collections),
            )
            for query in template.queries
        ],
    )


def _version_view(version: TemplateVersion) -> TemplateVersionResult:
    """Adapt one stored version: rename the description and copy the rest."""
    return TemplateVersionResult(
        name=version.description,
        purpose=version.purpose,
        tables=build_tables(version.submodels),
        # S14: a stored preview is copied untouched (it was computed by the
        # seed). Templates seeded before S13 carry none — the computed fallback
        # keeps the response valid instead of returning a missing field.
        preview=(
            version.preview
            if version.preview is not None
            else build_preview(version.submodels)
        ),
    )
