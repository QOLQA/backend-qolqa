from domain.repositories.solution.repo import ISolutionRepository
from domain.repositories.version.repo import IVersionRepository


async def delete_version(
    repository: IVersionRepository,
    solution_repository: ISolutionRepository,
    version_id: str,
    current_user_id: str,
) -> None:
    """Delete a version by its id.

    OWNERSHIP CHECK: raises Forbidden (mapped to 403) when the solution the
    version belongs to is not owned by the current user.

    When the deleted version was the solution's last saved one, the solution
    is repointed to the first remaining version (and its preview refreshed),
    so reopening the project never targets a version that no longer exists.
    """
    entity = await repository.get_by_id(version_id)

    solution = await solution_repository.get_by_id(entity.solution_id)
    solution.assert_owned_by(current_user_id)

    await repository.delete(version_id)

    if solution.last_version_saved != version_id:
        return

    remaining = await repository.get_by_solution_id(solution.id)
    if remaining:
        solution.record_saved_version(remaining[0])
    else:
        solution.clear_saved_version()
    await solution_repository.save(solution)
