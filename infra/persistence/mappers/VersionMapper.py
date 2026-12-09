from domain.entities.VersionEntity import VersionEntity
from infra.presentation.dtos.version.request import VersionCreateRequest
from infra.presentation.dtos.version.response import VersionResponse

from .submodel_codec import submodels_to_dict, submodels_to_entity


class VersionMapper:
    """Stateless mapper between raw MongoDB dicts, VersionEntity, and DTOs."""

    @staticmethod
    def to_entity(raw: dict) -> VersionEntity:
        """Convert a raw MongoDB dict to a domain VersionEntity.

        Used when Motor returns a plain dict (e.g. from find_one / cursor).
        The whole graph is rebuilt into real dataclasses recursively (see
        ``submodel_codec``), because nested values would otherwise stay plain
        dicts, which breaks ``to_persistence`` when an unchanged diagram is
        re-saved.
        """
        return VersionEntity(
            id=str(raw['_id']),
            submodels=submodels_to_entity(raw.get('submodels')),
            description=raw['description'],
            solution_id=str(raw['solution_id']),
        )

    @staticmethod
    def from_create_request(request: VersionCreateRequest) -> dict:
        """Convert a VersionCreateRequest DTO to a MongoDB-insertable dict."""
        return {
            'submodels': [s.model_dump() for s in request.submodels],
            'description': request.description,
            'solution_id': request.solution_id,
        }

    @staticmethod
    def to_response(entity: VersionEntity) -> VersionResponse:
        """Convert a domain VersionEntity to a VersionResponse DTO."""
        return VersionResponse(
            id=entity.id,
            submodels=entity.submodels,
            description=entity.description,
            solution_id=entity.solution_id,
        )

    @staticmethod
    def to_persistence(entity: VersionEntity) -> dict:
        """Convert a domain VersionEntity to a MongoDB-insertable/upsertable dict."""
        return {
            'submodels': submodels_to_dict(entity.submodels),
            'description': entity.description,
            'solution_id': entity.solution_id,
        }
