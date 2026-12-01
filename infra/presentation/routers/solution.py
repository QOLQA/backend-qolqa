import logging
import pprint

from fastapi import APIRouter, Request, status

from application.dtos.solution.commands import (
    CreateSolutionCommand,
    UpdateSolutionCommand,
)
from application.dtos.version.commands import CreateVersionCommand
from application.use_cases.solution.CreateSolution import create_solution
from application.use_cases.solution.DeleteSolution import delete_solution
from application.use_cases.solution.GetAllSolutionsForUser import (
    get_all_solutions_for_user,
)
from application.use_cases.solution.GetSolutionById import get_solution_by_id
from application.use_cases.solution.MarkVersionAsLastSaved import (
    mark_version_as_last_saved,
)
from application.use_cases.solution.UpdateSolution import update_solution
from application.use_cases.version.CreateVersion import create_version
from application.use_cases.version.UpdateVersion import update_version
from config.rate_limiter import limiter
from domain.errors import Forbidden, Missing
from infra.persistence.audit import log_access_denied, log_resource_operation
from infra.persistence.mappers import SolutionMapper, VersionMapper
from infra.presentation.dependencies import (
    CurrentUserDep,
    DatabaseDep,
    QueryRepoDep,
    SolutionRepoDep,
    VersionRepoDep,
)
from infra.presentation.dtos.solution.request import (
    SolutionCreateRequest,
    SolutionPartialUpdateRequest,
)
from infra.presentation.dtos.solution.response import SolutionResponse
from infra.presentation.dtos.version.request import (
    VersionCreateRequest,
    VersionPartialUpdateRequest,
    default_version_descriptions,
)
from infra.presentation.dtos.version.response import VersionResponse

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get('', response_model=list[SolutionResponse])
@limiter.limit("100/minute")
async def get_all_solutions_endpoint(
    request: Request,
    current_user: CurrentUserDep,
    solution_repository: SolutionRepoDep,
) -> list[SolutionResponse]:
    """Get all solutions owned by the current user."""
    entities = await get_all_solutions_for_user(solution_repository, str(current_user.id))

    log_resource_operation(
        action="solution.list",
        user_id=str(current_user.id),
        resource_type="solution",
        resource_id="all",
        status="success",
        ip_address=request.client.host if request.client else None,
    )

    return [SolutionMapper.to_response(e) for e in entities]


@router.post('', response_model=SolutionResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit("20/minute")
async def create_solution_endpoint(
    request: Request,
    solution_create: SolutionCreateRequest,
    current_user: CurrentUserDep,
    solution_repository: SolutionRepoDep,
    version_repository: VersionRepoDep,
) -> SolutionResponse:
    """Create a new solution with an initial version for the current user."""
    # 1. Create the solution
    command = CreateSolutionCommand(
        name=solution_create.name,
        last_version_saved=solution_create.last_version_saved,
        src_img=solution_create.src_img,
        user_id=str(current_user.id),
    )
    entity = await create_solution(solution_repository, command)

    # 2. Create the initial version
    version_command = CreateVersionCommand(
        submodels=[],
        description=default_version_descriptions[0],
        solution_id=entity.id,
        current_user_id=str(current_user.id),
    )
    version_entity = await create_version(
        version_repository, solution_repository, version_command
    )

    # 3. Mark it as the last saved version (also stores its preview)
    updated_entity = await mark_version_as_last_saved(solution_repository, entity, version_entity)

    logger.info("=" * 60)
    logger.info(">>>>>>>>>>>>> SOLUTION CREATED (clean arch):")
    logger.info(pprint.pformat(SolutionMapper.to_response(updated_entity).model_dump(), indent=2, width=100))
    logger.info("=" * 60)

    log_resource_operation(
        action="solution.create",
        user_id=str(current_user.id),
        resource_type="solution",
        resource_id=updated_entity.id,
        resource_name=updated_entity.name,
        status="success",
        ip_address=request.client.host if request.client else None,
    )

    return SolutionMapper.to_response(updated_entity)


@router.get('/{id}', response_model=SolutionResponse)
@limiter.limit("100/minute")
async def get_solution_endpoint(
    request: Request,
    id: str,
    current_user: CurrentUserDep,
    solution_repository: SolutionRepoDep,
    version_repository: VersionRepoDep,
) -> SolutionResponse:
    """Get a solution by ID — only if owned by the current user."""
    # Fetch base entity (no versions yet)
    entity = await solution_repository.get_by_id(id)

    # Ownership check — no domain use case needed since this is a read guard
    if entity.user_id != str(current_user.id):
        log_access_denied(
            action="solution.read",
            user_id=str(current_user.id),
            resource_type="solution",
            resource_id=str(id),
            reason="Not owner",
            ip_address=request.client.host if request.client else None,
        )
        raise Forbidden(msg="Not authorized to access this solution")

    # Fetch associated versions from the versions collection
    version_entities = await version_repository.get_by_solution_id(entity.id)
    entity = await get_solution_by_id(solution_repository, id, versions=version_entities)

    log_resource_operation(
        action="solution.read",
        user_id=str(current_user.id),
        resource_type="solution",
        resource_id=str(id),
        resource_name=entity.name,
        status="success",
        ip_address=request.client.host if request.client else None,
    )

    return SolutionMapper.to_response(entity)


@router.patch('/{id}', response_model=SolutionResponse)
@limiter.limit("30/minute")
async def update_solution_endpoint(
    request: Request,
    id: str,
    solution_update: SolutionPartialUpdateRequest,
    current_user: CurrentUserDep,
    solution_repository: SolutionRepoDep,
) -> SolutionResponse:
    """Update a solution — only if owned by the current user."""
    command = UpdateSolutionCommand(
        name=solution_update.name,
        last_version_saved=solution_update.last_version_saved,
        src_img=solution_update.src_img,
    )
    entity = await update_solution(
        solution_repository,
        id,
        command,
        str(current_user.id),
    )

    log_resource_operation(
        action="solution.update",
        user_id=str(current_user.id),
        resource_type="solution",
        resource_id=str(id),
        resource_name=entity.name,
        status="success",
        ip_address=request.client.host if request.client else None,
    )

    return SolutionMapper.to_response(entity)


@router.post('/{solution_id}/versions', response_model=VersionResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit("20/minute")
async def create_version_for_solution_endpoint(
    request: Request,
    solution_id: str,
    version_create: VersionCreateRequest,
    current_user: CurrentUserDep,
    solution_repository: SolutionRepoDep,
    version_repository: VersionRepoDep,
) -> VersionResponse:
    """Create a new version for a solution — only if the solution is owned by the current user."""
    # Verify solution ownership (ownership check in use case)
    solution_entity = await solution_repository.get_by_id(solution_id)
    if solution_entity.user_id != str(current_user.id):
        raise Forbidden(msg="Not authorized to create versions for this solution")

    # The URL decides the target solution, whatever the body says
    command = CreateVersionCommand(
        submodels=version_create.submodels,
        description=version_create.description,
        solution_id=solution_id,
        current_user_id=str(current_user.id),
    )
    version_entity = await create_version(version_repository, solution_repository, command)

    # Mark it as the last saved version (also stores its preview)
    await mark_version_as_last_saved(solution_repository, solution_entity, version_entity)

    log_resource_operation(
        action="version.create",
        user_id=str(current_user.id),
        resource_type="version",
        resource_id=version_entity.id,
        resource_name=version_create.description,
        status="success",
        ip_address=request.client.host if request.client else None,
    )

    return VersionMapper.to_response(version_entity)


@router.patch('/{solution_id}/versions/{version_id}', response_model=VersionResponse)
@limiter.limit("30/minute")
async def update_solution_version_endpoint(
    request: Request,
    solution_id: str,
    version_id: str,
    version_update: VersionPartialUpdateRequest,
    current_user: CurrentUserDep,
    solution_repository: SolutionRepoDep,
    version_repository: VersionRepoDep,
) -> VersionResponse:
    """Update a specific version of a solution — only if the solution is owned by the current user."""
    # Verify solution ownership
    solution_entity = await solution_repository.get_by_id(solution_id)
    if solution_entity.user_id != str(current_user.id):
        raise Forbidden(msg="Not authorized to modify this solution")

    # The version must belong to the solution in the URL
    current_version = await version_repository.get_by_id(version_id)
    if current_version.solution_id != solution_id:
        raise Missing(msg=f'The version {version_id} does not belong to solution {solution_id}.')

    # Update the version
    version_entity = await update_version(
        version_repository, solution_repository, version_id, version_update, str(current_user.id)
    )

    # Mark it as the last saved version, with the preview of what was just
    # stored (update_version returns the full version, not just the patch)
    await mark_version_as_last_saved(solution_repository, solution_entity, version_entity)

    log_resource_operation(
        action="version.update",
        user_id=str(current_user.id),
        resource_type="version",
        resource_id=version_id,
        resource_name=version_entity.description,
        status="success",
        ip_address=request.client.host if request.client else None,
    )

    return VersionMapper.to_response(version_entity)


@router.delete('/{id}', status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("10/minute")
async def delete_solution_endpoint(
    request: Request,
    id: str,
    current_user: CurrentUserDep,
    solution_repository: SolutionRepoDep,
    version_repository: VersionRepoDep,
    query_repository: QueryRepoDep,
    database: DatabaseDep,
) -> None:
    """Delete a solution and all associated versions and queries — only if owned by the current user."""
    # Fetch solution name for audit log before deletion
    entity = await solution_repository.get_by_id(id)

    await delete_solution(
        solution_repository=solution_repository,
        solution_id=id,
        current_user_id=str(current_user.id),
        version_repository=version_repository,
        query_repository=query_repository,
        database=database,
    )

    log_resource_operation(
        action="solution.delete",
        user_id=str(current_user.id),
        resource_type="solution",
        resource_id=str(id),
        resource_name=entity.name,
        status="success",
        ip_address=request.client.host if request.client else None,
    )

