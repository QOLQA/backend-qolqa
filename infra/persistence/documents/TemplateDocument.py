from datetime import datetime

from pydantic import Field

from domain.entities.TemplateEntity import TemplateQuery, TemplateVersion

from ..base import MongoBaseModel


class TemplateDocument(MongoBaseModel):
    """MongoDB document shape for the 'templates' collection.

    Inherits `id: PyObjectId` (aliased as `_id`) from MongoBaseModel. The `_id`
    is internal only: templates are addressed by their unique `slug`.
    """

    slug: str
    name: str
    description: str
    order: int = 0
    is_active: bool = True
    versions: list[TemplateVersion] = Field(default=[])
    queries: list[TemplateQuery] = Field(default=[])
    created_at: datetime | None = None
    updated_at: datetime | None = None
