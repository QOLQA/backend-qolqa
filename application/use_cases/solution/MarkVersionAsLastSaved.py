from domain.entities.SolutionEntity import SolutionEntity
from domain.entities.VersionEntity import VersionEntity
from domain.repositories.solution.repo import ISolutionRepository


async def mark_version_as_last_saved(
    solution_repository: ISolutionRepository,
    solution: SolutionEntity,
    version: VersionEntity,
) -> SolutionEntity:
    """Record `version` as the solution's last saved version and refresh its thumbnail.

    Called from every path that saves a version (create solution, create
    version, update version), so the preview always matches what the user sees
    when the project is reopened. Ownership must be checked by the caller.
    """
    solution.record_saved_version(version)
    return await solution_repository.save(solution)
