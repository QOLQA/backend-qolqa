import logging
from dataclasses import asdict
from datetime import UTC, datetime

from application.dtos.solution.SolutionRequest import SolutionCreateRequest
from domain.entities.SolutionEntity import SolutionEntity
from domain.entities.SolutionPreview import PreviewEdge, PreviewNode, SolutionPreview
from domain.entities.VersionEntity import VersionEntity
from infra.presentation.dtos.solution.response import (
    PreviewEdgeResponse,
    PreviewNodeResponse,
    SolutionPreviewResponse,
    SolutionResponse,
)
from infra.presentation.dtos.version.response import VersionResponse

logger = logging.getLogger(__name__)


class SolutionMapper:
    """Stateless mapper between raw MongoDB dicts, SolutionEntity, and DTOs."""

    @staticmethod
    def to_entity(raw: dict, versions: list[VersionEntity] | None = None) -> SolutionEntity:
        """Convert a raw MongoDB dict to a domain SolutionEntity.

        Used when Motor returns a plain dict (e.g. from find_one / cursor).
        Optionally accepts pre-fetched VersionEntity list (from versions collection).
        """
        return SolutionEntity(
            id=str(raw['_id']),
            name=raw['name'],
            user_id=raw['user_id'],
            last_version_saved=raw.get('last_version_saved', 'unknown'),
            src_img=raw.get('src_img', 'http://unknown.es'),
            last_updated_at=raw.get('last_updated_at'),
            preview=SolutionMapper.preview_from_raw(raw),
            versions=versions or [],
        )

    @staticmethod
    def preview_from_raw(raw: dict) -> SolutionPreview | None:
        """Read the stored preview, or None when it is missing or malformed.

        A broken preview must never break the solutions list: the card just
        shows its empty state until the next save rewrites it.
        """
        stored = raw.get('preview')
        if not stored:
            return None
        try:
            return SolutionPreview(
                nodes=[
                    PreviewNode(
                        id=str(n['id']),
                        x=int(n['x']),
                        y=int(n['y']),
                        cols=int(n['cols']),
                        nested_rows=int(n['nested_rows']),
                        submodel=int(n.get('submodel', 0)),
                    )
                    for n in stored.get('nodes', [])
                ],
                edges=[
                    PreviewEdge(source=str(e['source']), target=str(e['target']))
                    for e in stored.get('edges', [])
                ],
                total_nodes=int(stored.get('total_nodes', 0)),
            )
        except (KeyError, TypeError, ValueError, AttributeError):
            logger.warning("Ignoring malformed preview on solution %s", raw.get('_id'))
            return None

    @staticmethod
    def preview_to_raw(preview: SolutionPreview | None) -> dict | None:
        """Convert a SolutionPreview to a MongoDB-storable dict."""
        return asdict(preview) if preview is not None else None

    @staticmethod
    def preview_to_response(preview: SolutionPreview | None) -> SolutionPreviewResponse | None:
        """Convert a SolutionPreview to its response DTO."""
        if preview is None:
            return None
        return SolutionPreviewResponse(
            nodes=[PreviewNodeResponse(**asdict(n)) for n in preview.nodes],
            edges=[PreviewEdgeResponse(**asdict(e)) for e in preview.edges],
            total_nodes=preview.total_nodes,
        )

    @staticmethod
    def from_create_request(request: SolutionCreateRequest, user_id: str) -> dict:
        """Convert a SolutionCreateRequest DTO + injected user_id to a MongoDB-insertable dict."""
        return {
            'name': request.name,
            'last_version_saved': request.last_version_saved,
            'src_img': request.src_img,
            'user_id': user_id,
            'last_updated_at': datetime.now(UTC),
        }

    @staticmethod
    def to_response(entity: SolutionEntity) -> SolutionResponse:
        """Convert a domain SolutionEntity to a SolutionResponse DTO."""
        version_responses = [
            VersionResponse(
                id=v.id,
                submodels=v.submodels,
                description=v.description,
                solution_id=v.solution_id,
            )
            for v in entity.versions
        ]
        return SolutionResponse(
            id=entity.id,
            name=entity.name,
            user_id=entity.user_id,
            last_version_saved=entity.last_version_saved,
            src_img=entity.src_img,
            last_updated_at=entity.last_updated_at,
            preview=SolutionMapper.preview_to_response(entity.preview),
            versions=version_responses,
        )

    @staticmethod
    def to_persistence(entity: SolutionEntity) -> dict:
        """Convert a domain SolutionEntity to a MongoDB-insertable/upsertable dict."""
        return {
            'name': entity.name,
            'user_id': entity.user_id,
            'last_version_saved': entity.last_version_saved,
            'src_img': entity.src_img,
            'preview': SolutionMapper.preview_to_raw(entity.preview),
            'last_updated_at': datetime.now(UTC),
        }
