"""Result DTOs returned by the Solution use cases.

Plain dataclasses: the application layer never returns Pydantic models or HTTP
responses, the router maps them.
"""
from dataclasses import dataclass

from domain.entities.SolutionEntity import SolutionEntity


@dataclass(frozen=True)
class CreateSolutionResult:
    """Outcome of ``create_solution``.

    ``solution`` is the persisted entity, with ``last_version_saved`` and the
    preview already refreshed. The counters describe what was created for the
    new project, and ``template_slug`` is ``None`` when no template was cloned:
    the presentation layer uses it to decide whether the counters belong in the
    response (S4: without a template, the body is the pre-templates one).
    """

    solution: SolutionEntity
    versions_count: int
    queries_count: int
    template_slug: str | None = None
