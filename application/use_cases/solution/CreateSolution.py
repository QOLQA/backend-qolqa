"""Create a solution, optionally cloning a project template (S4, S5, S8).

The whole orchestration lives here — the router only builds the command, calls
this use case, audits and maps the result:

1. (template) validate the slug format → ``InvalidTemplateSlug`` (422);
2. (template) load the active template → ``Missing`` (404, "Plantilla no
   encontrada"); both checks run before any write;
3. insert the solution;
4. insert one version per template version, or the two empty default versions
   ("project v1.0" / "project v2.0") when no template was requested — the
   pre-templates behavior, kept byte-for-byte (S4);
5. insert one query per template query;
6. point ``last_version_saved`` at the version the project must open on and
   refresh the preview with the same use case that runs when saving a version;
7. if any step from the insert onwards fails — including an ambiguous insert
   failure and an ``asyncio.CancelledError`` interruption — delete the queries,
   the versions and the solution (S5 compensation), then re-raise the original
   error so the caller still gets a 500 without partial data. The solution id is
   generated before the insert, which is what lets the rollback find a row that
   may have been written even though the call raised.

The template document is only ever read: the project owns its own rows and its
own copy of the diagram (S4.8).
"""
import asyncio
import copy
import logging

from bson import ObjectId

from application.dtos.query.commands import CreateQueryCommand
from application.dtos.solution.commands import CreateSolutionCommand
from application.dtos.solution.results import CreateSolutionResult
from application.dtos.version.commands import CreateVersionCommand
from application.use_cases.query.CreateQuery import create_query
from application.use_cases.solution.RecordSavedVersion import record_saved_version
from application.use_cases.version.CreateVersion import create_version
from domain.entities.SolutionEntity import SolutionEntity
from domain.entities.TemplateEntity import SLUG_PATTERN, TemplateEntity
from domain.entities.VersionEntity import VersionEntity
from domain.errors import InvalidTemplateSlug, Missing
from domain.repositories.query.repo import IQueryRepository
from domain.repositories.solution.repo import ISolutionRepository
from domain.repositories.template.repo import ITemplateRepository
from domain.repositories.version.repo import IVersionRepository

logger = logging.getLogger(__name__)

# S4 ("exactamente el de hoy"): without a template the project is still seeded
# with these two empty versions, and last_version_saved points at the first.
DEFAULT_VERSION_DESCRIPTIONS = ('project v1.0', 'project v2.0')

# S4: missing *or* inactive template. The message is the response body.
TEMPLATE_NOT_FOUND = 'Plantilla no encontrada'


async def create_solution(
    repository: ISolutionRepository,
    command: CreateSolutionCommand,
    version_repository: IVersionRepository,
    query_repository: IQueryRepository,
    template_repository: ITemplateRepository,
) -> CreateSolutionResult:
    """Create a solution, cloning ``command.template`` when one was requested."""
    template_slug = _requested_template(command.template)
    template = (
        await _load_active_template(template_repository, template_slug)
        if template_slug is not None
        else None
    )

    solution = _new_solution(command)

    try:
        # The insert is inside the compensated region: the real repository
        # upserts and then re-fetches, so an ambiguous failure may have
        # persisted the row. The id is generated before the save, which is what
        # lets the rollback find it.
        solution = await repository.save(solution)

        versions = (
            await _clone_versions(
                version_repository, repository, template, solution, command.user_id
            )
            if template is not None
            else await _create_default_versions(
                version_repository, repository, solution, command.user_id
            )
        )
        queries_count = (
            await _clone_queries(
                query_repository, repository, template, solution, command.user_id
            )
            if template is not None
            else 0
        )
        # S4.6/S4.7 + S9: a cloned project opens on the last template version,
        # while the legacy path keeps opening "project v1.0".
        target = versions[-1] if template is not None else versions[0]
        solution = await record_saved_version(repository, solution, target)
    except asyncio.CancelledError as exc:
        # A cancelled request must not leave a half-built project: the cleanup
        # runs shielded so the cancellation already in flight cannot abort it,
        # and the cancellation is then re-raised untouched.
        await asyncio.shield(
            _compensate(
                repository, version_repository, query_repository, solution.id, exc
            )
        )
        raise
    except BaseException as exc:
        # Anything else (including KeyboardInterrupt/SystemExit) still cleans up
        # before propagating: only the cleanup runs, the error keeps its meaning.
        await _compensate(
            repository, version_repository, query_repository, solution.id, exc
        )
        raise

    return CreateSolutionResult(
        solution=solution,
        versions_count=len(versions),
        queries_count=queries_count,
        template_slug=template.slug if template is not None else None,
    )


# --------------------------------------------------------------------------- #
# Template resolution
# --------------------------------------------------------------------------- #
def _requested_template(template: str | None) -> str | None:
    """Return the slug to clone, or ``None`` for the legacy creation path.

    S4: absent, null, empty or blank means "no template". A non-blank value is
    validated exactly as received: the transport layer is what trims user input,
    so this boundary never silently rewrites the public identifier it looks up.
    """
    if template is None or not template.strip():
        return None

    return template


async def _load_active_template(
    template_repository: ITemplateRepository, slug: str
) -> TemplateEntity:
    """S4.1/S4.2: validate the format, then read the active template."""
    # ``fullmatch`` (not ``match``): the pattern must be anchored at the end too,
    # because ``$`` also matches before a trailing newline.
    if not SLUG_PATTERN.fullmatch(slug):
        raise InvalidTemplateSlug()

    template = await template_repository.get_active_by_slug(slug)
    if template is None:
        raise Missing(msg=TEMPLATE_NOT_FOUND)

    return template


# --------------------------------------------------------------------------- #
# Row creation
# --------------------------------------------------------------------------- #
def _new_solution(command: CreateSolutionCommand) -> SolutionEntity:
    return SolutionEntity.create(
        # Generated up front (same contract as CreateVersion/CreateQuery):
        # the domain factory requires a non-empty id, and the repository's
        # save() upserts by _id and re-fetches by it — an empty id breaks both.
        id=str(ObjectId()),
        name=command.name,
        user_id=command.user_id,
        last_version_saved=command.last_version_saved,
        src_img=command.src_img,
    )


async def _clone_versions(
    version_repository: IVersionRepository,
    repository: ISolutionRepository,
    template: TemplateEntity,
    solution: SolutionEntity,
    owner_id: str,
) -> list[VersionEntity]:
    """S4.4: one new version per template version.

    ``description`` and ``submodels`` are copied; the node/edge ids inside the
    graph travel with it because they are scoped to the version. The submodels
    are deep-copied so the project can never mutate the template in memory.
    """
    cloned: list[VersionEntity] = []
    for template_version in template.versions:
        cloned.append(
            await create_version(
                version_repository,
                repository,
                CreateVersionCommand(
                    submodels=copy.deepcopy(template_version.submodels),
                    description=template_version.description,
                    solution_id=solution.id,
                    current_user_id=owner_id,
                ),
            )
        )
    return cloned


async def _create_default_versions(
    version_repository: IVersionRepository,
    repository: ISolutionRepository,
    solution: SolutionEntity,
    owner_id: str,
) -> list[VersionEntity]:
    """S4 (no template): the two empty versions the API always created."""
    versions: list[VersionEntity] = []
    for description in DEFAULT_VERSION_DESCRIPTIONS:
        versions.append(
            await create_version(
                version_repository,
                repository,
                CreateVersionCommand(
                    submodels=[],
                    description=description,
                    solution_id=solution.id,
                    current_user_id=owner_id,
                ),
            )
        )
    return versions


async def _clone_queries(
    query_repository: IQueryRepository,
    repository: ISolutionRepository,
    template: TemplateEntity,
    solution: SolutionEntity,
    owner_id: str,
) -> int:
    """S4.5: one new query per template query, linked to the new solution."""
    for template_query in template.queries:
        await create_query(
            query_repository,
            repository,
            CreateQueryCommand(
                full_query=template_query.full_query,
                collections=list(template_query.collections),
                highlighted_words=list(template_query.highlighted_words),
                solution_id=solution.id,
                current_user_id=owner_id,
            ),
        )
    return len(template.queries)


# --------------------------------------------------------------------------- #
# Compensation (S5, option B)
# --------------------------------------------------------------------------- #
async def _compensate(
    repository: ISolutionRepository,
    version_repository: IVersionRepository,
    query_repository: IQueryRepository,
    solution_id: str,
    error: BaseException,
) -> None:
    """Delete everything created for ``solution_id`` after a failed creation.

    Children first. Every deletion is attempted on its own, so one failing
    cleanup never leaves the remaining rows orphaned: failures keep the full
    traceback (``logger.exception``) and a single warning line records the
    compensation itself (solution id, cleanups completed and the original error
    type). The caller always re-raises ``error``.
    """
    cleanups = (
        ('queries', query_repository.delete_by_solution_id),
        ('versions', version_repository.delete_by_solution_id),
        ('solution', repository.delete),
    )
    done: list[str] = []
    failed: list[str] = []
    for label, delete in cleanups:
        try:
            await delete(solution_id)
        except Exception:  # cleanup must never mask the original failure
            failed.append(label)
            logger.exception(
                'Create-solution compensation failed to delete the %s of solution %s',
                label,
                solution_id,
            )
        else:
            done.append(label)

    logger.warning(
        'Create-solution compensation for solution %s after %s: %d/%d cleanups done%s',
        solution_id,
        type(error).__name__,
        len(done),
        len(cleanups),
        f' (failed: {", ".join(failed)})' if failed else '',
    )
