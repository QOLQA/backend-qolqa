
from pydantic import BaseModel, Field, field_validator


class SolutionCreateRequest(BaseModel):
    """DTO for creating a new solution. user_id is injected from auth, NOT provided by client."""

    name: str = Field(min_length=1, max_length=200)
    last_version_saved: str = Field(default="unknown", max_length=100)
    src_img: str = Field(default="", max_length=500)
    # S4: optional template slug to clone into the new project. Absent, null or
    # blank keeps the pre-templates behavior (two empty default versions).
    # Bounded like its siblings (last_version_saved, version solution_id): a
    # longer value is a transport error (422), not a domain lookup.
    template: str | None = Field(default=None, max_length=100)

    @field_validator('name')
    @classmethod
    def name_must_not_be_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError('name cannot be empty')
        return v.strip()

    @field_validator('template')
    @classmethod
    def template_must_not_be_blank(cls, v: str | None) -> str | None:
        """Normalize at the boundary: null/empty/blank means "no template"."""
        if v is None:
            return None
        return v.strip() or None


class SolutionPartialUpdateRequest(BaseModel):
    """DTO for partially updating a solution. All fields are optional. user_id cannot be updated."""

    name: str | None = Field(None, min_length=1, max_length=200)
    last_version_saved: str | None = Field(None, max_length=100)
    src_img: str | None = Field(None, max_length=500)

    @field_validator('name')
    @classmethod
    def name_must_not_be_empty(cls, v: str | None) -> str | None:
        if v is not None and (not v or not v.strip()):
            raise ValueError('name cannot be empty')
        return v.strip() if v else v