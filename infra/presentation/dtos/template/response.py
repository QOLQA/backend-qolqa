"""Response DTOs of the template catalogue (S3 listing, S14 detail).

Strict on purpose: the frontend validates the whole body and treats one
malformed field as a broken response, so an invalid read model fails here (a
500) instead of being serialized as-is. Every string is non-empty, every counter
is ``>= 0``, and the detail never declares ``submodels``, ``_id``,
``solution_id`` or ``highlighted_words`` — the fields are absent from the model,
not blanked at runtime.

The detail's thumbnail reuses ``SolutionPreviewResponse``, the DTO the project
cards already use: a template version and a project created from it are drawn
from identical data (S12).
"""
from typing import Annotated

from pydantic import BaseModel, Field

from application.dtos.template.results import (
    TemplateDetailResult,
    TemplateVersionResult,
)
from domain.entities.TemplateEntity import TemplateSummary
from infra.presentation.dtos.solution.response import SolutionPreviewResponse

# The strict string type both template bodies share: never empty.
NonEmptyStr = Annotated[str, Field(min_length=1)]


class TemplateListItem(BaseModel):
    """One row of the ``GET /templates`` listing (S3).

    ``_id``, ``versions`` and ``queries`` are deliberately absent — the listing
    exposes counters only.
    """

    slug: NonEmptyStr
    name: NonEmptyStr
    description: NonEmptyStr
    versions_count: int = Field(ge=0)
    queries_count: int = Field(ge=0)

    @classmethod
    def from_summary(cls, summary: TemplateSummary) -> "TemplateListItem":
        """Adapt the repository read model to the HTTP contract (no business logic)."""
        return cls(
            slug=summary.slug,
            name=summary.name,
            description=summary.description,
            versions_count=summary.versions_count,
            queries_count=summary.queries_count,
        )


class TemplateTableItem(BaseModel):
    """One table of a template version (S12): its name and drawn field count."""

    name: NonEmptyStr
    fields_count: int = Field(ge=0)


class TemplateQueryItem(BaseModel):
    """One query of the template (S14): no ``highlighted_words``, by design."""

    full_query: NonEmptyStr
    collections: list[NonEmptyStr] = []


class TemplateVersionDetail(BaseModel):
    """One version of the detail (S14).

    ``name`` is the stored ``description``; ``preview`` is the same shape the
    project card shows, so the client draws both with one component.
    """

    name: NonEmptyStr
    purpose: NonEmptyStr
    tables: list[TemplateTableItem] = []
    preview: SolutionPreviewResponse

    @classmethod
    def from_result(cls, version: TemplateVersionResult) -> "TemplateVersionDetail":
        """Adapt the application read model to the HTTP contract."""
        return cls(
            name=version.name,
            purpose=version.purpose,
            tables=[
                TemplateTableItem(name=table.name, fields_count=table.fields_count)
                for table in version.tables
            ],
            preview=SolutionPreviewResponse.model_validate(version.preview.to_dict()),
        )


class TemplateDetail(BaseModel):
    """The ``GET /templates/{slug}`` body (S14).

    ``tables_count`` is the table count of the last version — the one a new
    project opens on — so the client can size the card before reading
    ``versions``.
    """

    slug: NonEmptyStr
    name: NonEmptyStr
    description: NonEmptyStr
    versions_count: int = Field(ge=0)
    queries_count: int = Field(ge=0)
    tables_count: int = Field(ge=0)
    versions: list[TemplateVersionDetail] = []
    queries: list[TemplateQueryItem] = []

    @classmethod
    def from_detail(cls, detail: TemplateDetailResult) -> "TemplateDetail":
        """Adapt the application read model to the HTTP contract."""
        return cls(
            slug=detail.slug,
            name=detail.name,
            description=detail.description,
            versions_count=detail.versions_count,
            queries_count=detail.queries_count,
            tables_count=detail.tables_count,
            versions=[
                TemplateVersionDetail.from_result(version)
                for version in detail.versions
            ],
            queries=[
                TemplateQueryItem(
                    full_query=query.full_query, collections=list(query.collections)
                )
                for query in detail.queries
            ],
        )
