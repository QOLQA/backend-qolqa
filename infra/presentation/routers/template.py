from fastapi import APIRouter, Request, status

from application.use_cases.template.ListTemplates import list_templates
from config.rate_limiter import limiter
from infra.persistence.audit import log_resource_operation
from infra.presentation.dependencies import CurrentUserDep, TemplateRepoDep
from infra.presentation.dtos.template.response import TemplateListItem

router = APIRouter()


@router.get('', response_model=list[TemplateListItem], status_code=status.HTTP_200_OK)
@limiter.limit("100/minute")
async def list_templates_endpoint(
    request: Request,
    current_user: CurrentUserDep,
    template_repository: TemplateRepoDep,
) -> list[TemplateListItem]:
    """List the active project templates, ordered by ``order``.

    Templates are global catalogue data: any authenticated user may list them
    (no owner filter, no 403 path).
    """
    summaries = await list_templates(template_repository)

    log_resource_operation(
        action="template.list",
        user_id=str(current_user.id),
        resource_type="template",
        resource_id="all",
        status="success",
        ip_address=request.client.host if request.client else None,
    )

    return [TemplateListItem.from_summary(summary) for summary in summaries]
