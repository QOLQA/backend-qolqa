from fastapi import APIRouter, Request, Response, status

from application.dtos.template.queries import GetTemplateDetailQuery
from application.use_cases.template.GetTemplateDetail import get_template_detail
from application.use_cases.template.ListTemplates import list_templates
from config.rate_limiter import limiter
from infra.persistence.audit import log_resource_operation
from infra.presentation.dependencies import CurrentUserDep, TemplateRepoDep
from infra.presentation.dtos.template.response import TemplateDetail, TemplateListItem

router = APIRouter()

# S14: templates change only when the seed runs, so the detail is worth a short
# cache. ``private`` keeps it out of shared caches — the body is behind auth.
TEMPLATE_DETAIL_CACHE_CONTROL = 'private, max-age=300'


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


@router.get('/{slug}', response_model=TemplateDetail, status_code=status.HTTP_200_OK)
@limiter.limit("100/minute")
async def get_template_detail_endpoint(
    request: Request,
    response: Response,
    slug: str,
    current_user: CurrentUserDep,
    template_repository: TemplateRepoDep,
) -> TemplateDetail:
    """Return one active template with its versions, tables and queries (S14).

    The slug format is validated by the use case (not by a path regex) so an
    invalid slug answers the domain's ``422 {"detail": "<string>"}`` instead of
    FastAPI's list-shaped validation error. Missing or inactive → 404. Templates
    are global: any authenticated user reads them, so there is no 403 path.
    """
    detail = await get_template_detail(
        template_repository, GetTemplateDetailQuery(slug=slug)
    )

    log_resource_operation(
        action="template.detail",
        user_id=str(current_user.id),
        resource_type="template",
        resource_id=slug,
        status="success",
        ip_address=request.client.host if request.client else None,
    )

    response.headers['Cache-Control'] = TEMPLATE_DETAIL_CACHE_CONTROL
    return TemplateDetail.from_detail(detail)
