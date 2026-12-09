from domain.entities.SolutionEntity import SolutionEntity
from domain.entities.VersionEntity import VersionEntity
from domain.repositories.solution.repo import ISolutionRepository


async def record_saved_version(
    solution_repository: ISolutionRepository,
    solution: SolutionEntity,
    version: VersionEntity,
) -> SolutionEntity:
    """Mark ``version`` as the solution's last saved version and refresh its preview.

    Called from every path that saves a version (create solution, create or
    duplicate version, update version) so the thumbnail always shows what the
    user gets when reopening the project. Ownership must be checked by the caller.
    """
    solution.record_saved_version(version)
    return await solution_repository.save(solution)
