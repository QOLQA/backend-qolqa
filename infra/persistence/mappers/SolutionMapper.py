from datetime import UTC, datetime

from application.dtos.solution.results import CreateSolutionResult
from application.dtos.solution.SolutionRequest import SolutionCreateRequest
from domain.entities.SolutionEntity import SolutionEntity
from domain.entities.SolutionPreview import SolutionPreview
from domain.entities.VersionEntity import VersionEntity
from infra.presentation.dtos.solution.response import (
    SolutionCreateResponse,
    SolutionPreviewResponse,
    SolutionResponse,
)
from infra.presentation.dtos.version.response import VersionResponse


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
            # Missing field → "" (no image). A stored legacy placeholder is
            # returned untouched: existing documents are not migrated.
            src_img=raw.get('src_img', ''),
            last_updated_at=raw.get('last_updated_at'),
            versions=versions or [],
            # A missing or malformed stored preview must not break the list
            preview=SolutionPreview.from_dict(raw.get('preview')),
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
            versions=version_responses,
            preview=(
                SolutionPreviewResponse.model_validate(entity.preview.to_dict())
                if entity.preview is not None
                else None
            ),
        )

    @staticmethod
    def to_persistence(entity: SolutionEntity) -> dict:
        """Convert a domain SolutionEntity to a MongoDB-insertable/upsertable dict."""
        return {
            'name': entity.name,
            'user_id': entity.user_id,
            'last_version_saved': entity.last_version_saved,
            'src_img': entity.src_img,
            'last_updated_at': datetime.now(UTC),
            'preview': entity.preview.to_dict() if entity.preview is not None else None,
        }

    @staticmethod
    def to_create_response(result: CreateSolutionResult) -> SolutionCreateResponse:
        """Build the ``POST /solutions`` response from the use-case result.

        S4: the clone counters are only included when a template was used. Every
        inherited field is passed explicitly so it stays in the body (``None``
        values included) under ``response_model_exclude_unset=True``.
        """
        fields = SolutionMapper.to_response(result.solution).model_dump()
        if result.template_slug is not None:
            fields['versions_count'] = result.versions_count
            fields['queries_count'] = result.queries_count

        return SolutionCreateResponse(**fields)
