"""
Solution Commands - Frozen dataclasses for application use cases.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class CreateSolutionCommand:
    """Command to create a new solution.

    ``template`` is the optional public template slug to clone into the new
    project (S4). Absent, ``None`` or blank keeps the default empty versions.
    """
    name: str
    last_version_saved: str = "unknown"
    src_img: str = ""
    user_id: str = ""  # Injected from auth context
    template: str | None = None


@dataclass(frozen=True)
class UpdateSolutionCommand:
    """Command to partially update a solution."""
    name: str | None = None
    last_version_saved: str | None = None
    src_img: str | None = None


@dataclass(frozen=True)
class DeleteSolutionCommand:
    """Command to delete a solution."""
    solution_id: str
    current_user_id: str