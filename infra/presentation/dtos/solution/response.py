from datetime import datetime

from pydantic import BaseModel, Field

from infra.presentation.dtos.version.response import VersionResponse


class PreviewNodeResponse(BaseModel):
    """A table of the thumbnail: position, submodel index and row counts."""

    id: str
    x: float
    y: float
    submodel: int
    cols: int
    nested_rows: int


class PreviewEdgeResponse(BaseModel):
    """A relationship line between two thumbnail tables."""

    source: str
    target: str


class SolutionPreviewResponse(BaseModel):
    """Structure-only summary of the last saved diagram, for project thumbnails."""

    nodes: list[PreviewNodeResponse] = []
    edges: list[PreviewEdgeResponse] = []
    total_nodes: int = 0


class SolutionResponse(BaseModel):
    """DTO for solution API responses. _id is always a plain string (MongoDB convention)."""

    id: str = Field(min_length=1, serialization_alias="_id")
    name: str
    user_id: str
    last_version_saved: str
    src_img: str
    last_updated_at: datetime | None = None
    versions: list[VersionResponse] = []
    # None until a version has been saved (or when the stored one is malformed)
    preview: SolutionPreviewResponse | None = None

    class Config:
        populate_by_name = True


class SolutionCreateResponse(SolutionResponse):
    """Response of ``POST /solutions``.

    S4: when the request carried a ``template``, the counters of what was cloned
    are added. Without a template the body must stay byte-for-byte the one the
    API returned before the templates feature, so the endpoint serializes this
    model with ``response_model_exclude_unset=True``: a field that is not
    explicitly set is left out, and every inherited field is always set by the
    mapper (including ``preview`` and ``versions``, even when null/empty).
    """

    versions_count: int | None = None
    queries_count: int | None = None