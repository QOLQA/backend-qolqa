from datetime import datetime

from pydantic import BaseModel, Field

from infra.presentation.dtos.version.response import VersionResponse


class PreviewNodeResponse(BaseModel):
    """One table of a solution thumbnail."""

    id: str
    x: int
    y: int
    submodel: int = Field(default=0, ge=0, description="Submodel index; picks the header color like on the canvas.")
    cols: int = Field(ge=0, description="Columns of the table itself.")
    nested_rows: int = Field(ge=0, description="Rows added by nested tables (header + columns, recursively).")


class PreviewEdgeResponse(BaseModel):
    """A relationship line between two thumbnail tables."""

    source: str
    target: str


class SolutionPreviewResponse(BaseModel):
    """Lightweight summary of the last saved version, used to draw the project card thumbnail."""

    nodes: list[PreviewNodeResponse] = []
    edges: list[PreviewEdgeResponse] = []
    total_nodes: int = Field(default=0, ge=0, description="Tables in the version, including those left out by the cap.")


class SolutionResponse(BaseModel):
    """DTO for solution API responses. _id is always a plain string (MongoDB convention)."""

    id: str = Field(min_length=1, serialization_alias="_id")
    name: str
    user_id: str
    last_version_saved: str
    src_img: str
    last_updated_at: datetime | None = None
    preview: SolutionPreviewResponse | None = None
    versions: list[VersionResponse] = []

    class Config:
        populate_by_name = True