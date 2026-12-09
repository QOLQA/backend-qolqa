from pydantic import BaseModel, Field

from domain.entities.TemplateEntity import TemplateSummary


class TemplateListItem(BaseModel):
    """One row of the ``GET /templates`` listing (S3).

    Strict on purpose: the frontend validates the whole body and treats one
    malformed item as a broken response, so a stored summary that violates these
    types fails here instead of being serialized as-is. ``_id``, ``versions``
    and ``queries`` are deliberately absent — the listing exposes counters only.
    """

    slug: str = Field(min_length=1)
    name: str = Field(min_length=1)
    description: str = Field(min_length=1)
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
