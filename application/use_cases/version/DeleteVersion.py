from application.use_cases.solution.MarkVersionAsLastSaved import (
    mark_version_as_last_saved,
)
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
    is pointed at the first remaining version (the one the editor switches to
    after a delete) and its preview is rebuilt from it. Otherwise reopening the
    project would look for a version that no longer exists.
    """
    entity = await repository.get_by_id(version_id)

    solution = await solution_repository.get_by_id(entity.solution_id)
    solution.assert_owned_by(current_user_id)

    await repository.delete(version_id)

    if solution.last_version_saved != version_id:
        return

    remaining = await repository.get_by_solution_id(solution.id)
    if remaining:
        await mark_version_as_last_saved(solution_repository, solution, remaining[0])
    else:
        solution.clear_saved_version()
        await solution_repository.save(solution)
