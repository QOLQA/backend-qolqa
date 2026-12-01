
from pydantic import BaseModel, Field, field_validator

from domain.entities.VersionEntity import Submodel

# Matches the frontend naming convention "<base> vX.Y" used to derive
# the names of duplicated and new versions.
INITIAL_VERSION_DESCRIPTION = "project v1.0"


class VersionCreateRequest(BaseModel):
    """DTO for creating a new version."""

    submodels: list[Submodel] = Field(default=[])
    description: str = Field(min_length=1, max_length=500)
    solution_id: str = Field(min_length=1, max_length=100)

    @field_validator('description')
    @classmethod
    def description_must_not_be_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError('description cannot be empty')
        return v.strip()

    @field_validator('solution_id')
    @classmethod
    def solution_id_must_not_be_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError('solution_id cannot be empty')
        return v.strip()


class VersionPartialUpdateRequest(BaseModel):
    """DTO for partially updating a version. All fields are optional."""

    submodels: list[Submodel] | None = None
    description: str | None = Field(None, min_length=1, max_length=500)
    solution_id: str | None = Field(None, min_length=1, max_length=100)

    @field_validator('description')
    @classmethod
    def description_must_not_be_empty(cls, v: str | None) -> str | None:
        if v is not None and (not v or not v.strip()):
            raise ValueError('description cannot be empty')
        return v.strip() if v else v

    @field_validator('solution_id')
    @classmethod
    def solution_id_must_not_be_empty(cls, v: str | None) -> str | None:
        if v is not None and (not v or not v.strip()):
            raise ValueError('solution_id cannot be empty')
        return v.strip() if v else v