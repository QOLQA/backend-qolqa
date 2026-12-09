from domain.entities.TemplateEntity import TemplateSummary
from domain.repositories.template.repo import ITemplateRepository


async def list_templates(repository: ITemplateRepository) -> list[TemplateSummary]:
    """Return the active templates as listing summaries, ordered by ``order``.

    Takes no input: the listing is the whole public catalogue. The active/order
    filtering and the counters stay in the repository (one aggregation, no
    versions/queries loaded), so this use case is pure orchestration and stays
    framework-agnostic.
    """
    return await repository.list_active_summaries()
