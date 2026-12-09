"""POST /solutions with an optional ``template`` slug (S4, S5, S6.2-S6.5, S9).

The contract under test:

- without a template nothing changes — pinned in ``test_create_solution.py``;
- with a template the new project gets one cloned version per template version
  and one cloned query per template query (new ``_id`` + the new ``solution_id``,
  graph ids copied as they are), ``last_version_saved`` points at the **last**
  cloned version and the preview is refreshed exactly like saving a version does;
- the template document is never written;
- ``^[a-z0-9-]+$`` violation → 422 ``{"detail": "..."}``, missing/inactive slug →
  404 ``{"detail": "Plantilla no encontrada"}``, both **before** any write;
- a failure after the solution insert compensates (queries, versions, solution)
  and still answers 500, so no partial project is left behind.

The inactive-slug rule is enforced by the repository query
(``{"slug": slug, "is_active": True}``, pinned in ``test_template_repo.py``), so
here the repository double answers ``None`` for "missing or inactive".

Repositories are mocked at the repository level (class methods patched with
``AsyncMock``), never at the Motor level, per the project testing conventions.
"""

import asyncio
import logging
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from bson import ObjectId
from fastapi import status

from application.dtos.solution.commands import CreateSolutionCommand
from application.use_cases.solution.CreateSolution import (
    TEMPLATE_NOT_FOUND,
    create_solution,
)
from domain.entities.SolutionEntity import SolutionEntity
from domain.entities.TemplateEntity import (
    SLUG_PATTERN,
    TemplateEntity,
    TemplateQuery,
    TemplateVersion,
)
from domain.entities.VersionEntity import (
    Column,
    Edge,
    NestedNode,
    Node,
    Position,
    Submodel,
)
from domain.errors import InvalidTemplateSlug, Missing

OWNER_ID = str(ObjectId())

USE_CASE_LOGGER = "application.use_cases.solution.CreateSolution"

SOLUTION_REPO = "infra.persistence.repositories.SolutionRepositoryImpl"
VERSION_REPO = "infra.persistence.repositories.VersionRepositoryImpl"
QUERY_REPO = "infra.persistence.repositories.QueryRepositoryImpl"
TEMPLATE_REPO = "infra.persistence.repositories.TemplateRepositoryImpl"

# The pre-templates body plus the two counters S4 adds for the template path.
SOLUTION_BODY_KEYS = [
    "_id",
    "name",
    "user_id",
    "last_version_saved",
    "src_img",
    "last_updated_at",
    "versions",
    "preview",
]
TEMPLATE_BODY_KEYS = [*SOLUTION_BODY_KEYS, "versions_count", "queries_count"]

# S4: missing or inactive template — the body is part of the contract.
TEMPLATE_NOT_FOUND_BODY = {"detail": "Plantilla no encontrada"}

# S4.1: the slug format the frontend must not be able to break.
INVALID_SLUGS = ["Ecommerce", "ecommerce_1", "mi plantilla", "ecommerce!", "ecommerce/../x"]


def a_node(node_id: str, name: str, nested_nodes: list[NestedNode] | None = None) -> Node:
    return Node(
        id=node_id,
        name=name,
        type="entity",
        position=Position(x=0.0, y=0.0),
        cols=[Column(id=f"{node_id}-id", name="id", type="int")],
        nested_nodes=nested_nodes,
    )


def make_template() -> TemplateEntity:
    """Two contrasting versions (referenced vs embedded) and three queries."""
    referenced = TemplateVersion(
        description="project v1.0",
        purpose="Normalizada: referencias entre colecciones",
        submodels=[
            Submodel(
                nodes=[a_node("customers", "customers"), a_node("orders", "orders")],
                edges=[
                    Edge(id="edge-customers-orders", source="customers", target="orders"),
                ],
            )
        ],
    )
    embedded = TemplateVersion(
        description="project v2.0",
        purpose="Desnormalizada: documentos embebidos",
        submodels=[
            Submodel(
                nodes=[
                    a_node(
                        "orders-embedded",
                        "orders",
                        nested_nodes=[
                            NestedNode(
                                id="items",
                                name="items",
                                cols=[Column(id="sku", name="sku", type="string")],
                            )
                        ],
                    )
                ],
                edges=[],
            )
        ],
    )
    return TemplateEntity(
        slug="ecommerce",
        name="E-commerce simple",
        description="Productos, clientes, pedidos y pagos",
        versions=[referenced, embedded],
        queries=[
            TemplateQuery(
                full_query="db.orders.find({})",
                collections=["orders"],
                highlighted_words=["orders"],
            ),
            TemplateQuery(
                full_query="db.customers.aggregate([])",
                collections=["customers"],
                highlighted_words=["customers"],
            ),
            TemplateQuery(
                full_query="db.orders.explain()",
                collections=["orders"],
                highlighted_words=["explain"],
            ),
        ],
        order=1,
    )


# The preview of the LAST cloned version (v2.0): one embedded table.
EMBEDDED_PREVIEW = {
    "nodes": [
        {
            "id": "orders-embedded",
            "x": 0.0,
            "y": 0.0,
            "submodel": 0,
            "cols": 1,
            "nested_rows": 2,
        }
    ],
    "edges": [],
    "total_nodes": 1,
}


def _command(template: str | None = "ecommerce") -> CreateSolutionCommand:
    return CreateSolutionCommand(name="Mi tienda", user_id=OWNER_ID, template=template)


def fake_repositories(owner_id: str = OWNER_ID) -> SimpleNamespace:
    """Repository-level doubles for the use case (no Motor, no FastAPI)."""
    solution_repo = AsyncMock()
    solution_repo.save.side_effect = lambda entity: entity
    # create_version/create_query re-read the solution to check ownership.
    solution_repo.get_by_id.side_effect = lambda solution_id: SolutionEntity(
        id=solution_id, name="Mi tienda", user_id=owner_id
    )
    version_repo = AsyncMock()
    version_repo.save.side_effect = lambda entity: entity
    query_repo = AsyncMock()
    query_repo.save.side_effect = lambda entity: entity
    template_repo = AsyncMock()
    return SimpleNamespace(
        solution=solution_repo,
        version=version_repo,
        query=query_repo,
        template=template_repo,
    )


async def run_use_case(repos: SimpleNamespace, command: CreateSolutionCommand):
    return await create_solution(
        repos.solution, command, repos.version, repos.query, repos.template
    )


@contextmanager
def patched_repositories(owner_id: str, template: TemplateEntity | None):
    """Patch every repository method the POST /solutions flow touches."""
    with patch(f"{SOLUTION_REPO}.save", new_callable=AsyncMock) as save_solution, patch(
        f"{SOLUTION_REPO}.get_by_id", new_callable=AsyncMock
    ) as get_solution, patch(f"{SOLUTION_REPO}.delete", new_callable=AsyncMock) as delete_solution, patch(
        f"{VERSION_REPO}.save", new_callable=AsyncMock
    ) as save_version, patch(
        f"{VERSION_REPO}.delete_by_solution_id", new_callable=AsyncMock
    ) as delete_versions, patch(
        f"{QUERY_REPO}.save", new_callable=AsyncMock
    ) as save_query, patch(
        f"{QUERY_REPO}.delete_by_solution_id", new_callable=AsyncMock
    ) as delete_queries, patch(
        f"{TEMPLATE_REPO}.get_active_by_slug", new_callable=AsyncMock
    ) as get_template, patch(
        f"{TEMPLATE_REPO}.upsert_by_slug", new_callable=AsyncMock
    ) as upsert_template:
        save_solution.side_effect = lambda entity: entity
        get_solution.side_effect = lambda solution_id: SolutionEntity(
            id=solution_id, name="Mi tienda", user_id=owner_id
        )
        save_version.side_effect = lambda entity: entity
        save_query.side_effect = lambda entity: entity
        get_template.return_value = template
        yield SimpleNamespace(
            save_solution=save_solution,
            get_solution=get_solution,
            delete_solution=delete_solution,
            save_version=save_version,
            delete_versions=delete_versions,
            save_query=save_query,
            delete_queries=delete_queries,
            get_template=get_template,
            upsert_template=upsert_template,
        )


@pytest.mark.integration
class TestCreateSolutionFromTemplate:
    """S4/S6.3: clone the template into an independent project, 201 with counters."""

    @pytest.mark.asyncio
    async def test_clones_versions_and_queries_and_opens_on_the_last_version(
        self, authenticated_client, mock_user
    ):
        template = make_template()

        with patched_repositories(str(mock_user.id), template) as mocks:
            response = await authenticated_client.post(
                "/solutions", json={"name": "Mi tienda", "template": "ecommerce"}
            )

        assert response.status_code == status.HTTP_201_CREATED
        body = response.json()
        new_solution_id = body["_id"]

        # Today's fields plus the two counters, and nothing else.
        assert list(body) == TEMPLATE_BODY_KEYS
        assert body["name"] == "Mi tienda"
        assert body["user_id"] == str(mock_user.id)
        assert body["src_img"] == ""
        assert body["versions"] == []
        assert body["versions_count"] == 2
        assert body["queries_count"] == 3

        # One version per template version: new id, the new solution_id, the
        # description and the graph copied with its node/edge ids intact.
        cloned_versions = [call.args[0] for call in mocks.save_version.await_args_list]
        assert [version.description for version in cloned_versions] == [
            "project v1.0",
            "project v2.0",
        ]
        for cloned in cloned_versions:
            assert ObjectId.is_valid(cloned.id)
            assert cloned.solution_id == new_solution_id
        assert cloned_versions[0].id != cloned_versions[1].id
        assert [node.id for node in cloned_versions[0].submodels[0].nodes] == [
            "customers",
            "orders",
        ]
        assert cloned_versions[0].submodels[0].edges[0].id == "edge-customers-orders"
        assert cloned_versions[0].submodels[0].edges[0].source == "customers"
        assert [node.id for node in cloned_versions[1].submodels[0].nodes] == [
            "orders-embedded"
        ]
        assert cloned_versions[1].submodels[0].nodes[0].nested_nodes[0].id == "items"

        # S4.6 + S4.7/S9: the project opens on the last version, with its preview.
        assert body["last_version_saved"] == cloned_versions[-1].id
        assert body["preview"] == EMBEDDED_PREVIEW
        persisted = mocks.save_solution.await_args_list[-1].args[0]
        assert persisted.id == new_solution_id
        assert persisted.last_version_saved == cloned_versions[-1].id
        assert persisted.preview.to_dict() == EMBEDDED_PREVIEW

        # One query per template query: new id, the new solution_id, same text.
        cloned_queries = [call.args[0] for call in mocks.save_query.await_args_list]
        assert [query.full_query for query in cloned_queries] == [
            query.full_query for query in template.queries
        ]
        for cloned in cloned_queries:
            assert ObjectId.is_valid(cloned.id)
            assert cloned.solution_id == new_solution_id
        assert len({query.id for query in cloned_queries}) == 3

        # The template was read by slug and never written (S4.8).
        mocks.get_template.assert_awaited_once_with("ecommerce")
        mocks.upsert_template.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_the_template_document_is_never_written(
        self, authenticated_client, mock_user
    ):
        template = make_template()
        before = (
            [version.description for version in template.versions],
            [query.full_query for query in template.queries],
            template.versions[0].submodels[0].nodes[0].name,
        )

        with patched_repositories(str(mock_user.id), template) as mocks:
            response = await authenticated_client.post(
                "/solutions", json={"name": "Mi tienda", "template": "ecommerce"}
            )
            cloned = mocks.save_version.await_args_list[0].args[0]
            # S4.8: the project is independent — editing the clone must not reach
            # the template, so the graph is deep-copied, not shared.
            cloned.submodels[0].nodes[0].name = "renamed-in-the-project"

        assert response.status_code == status.HTTP_201_CREATED
        assert (
            [version.description for version in template.versions],
            [query.full_query for query in template.queries],
            template.versions[0].submodels[0].nodes[0].name,
        ) == before
        assert cloned.submodels[0].nodes[0] is not template.versions[0].submodels[0].nodes[0]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("slug", INVALID_SLUGS)
    async def test_invalid_slug_format_is_422_with_a_detail_and_creates_nothing(
        self, authenticated_client, mock_user, slug
    ):
        with patched_repositories(str(mock_user.id), make_template()) as mocks:
            response = await authenticated_client.post(
                "/solutions", json={"name": "Mi tienda", "template": slug}
            )

        assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        # The frontend renders `detail`, so it must be a string, not the
        # FastAPI validation-error list.
        assert response.json() == {
            "detail": "El formato de la plantilla no es válido (debe cumplir ^[a-z0-9-]+$)"
        }
        mocks.save_solution.assert_not_awaited()
        mocks.save_version.assert_not_awaited()
        mocks.save_query.assert_not_awaited()
        mocks.get_template.assert_not_awaited()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("template", [None], ids=["missing-or-inactive"])
    async def test_missing_or_inactive_template_is_404_with_the_contract_body(
        self, authenticated_client, mock_user, template
    ):
        with patched_repositories(str(mock_user.id), template) as mocks:
            response = await authenticated_client.post(
                "/solutions", json={"name": "Mi tienda", "template": "ecommerce"}
            )

        assert response.status_code == status.HTTP_404_NOT_FOUND
        assert response.json() == TEMPLATE_NOT_FOUND_BODY
        # The slug is looked up as given, and nothing is created.
        mocks.get_template.assert_awaited_once_with("ecommerce")
        mocks.save_solution.assert_not_awaited()
        mocks.save_version.assert_not_awaited()
        mocks.save_query.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_query_insert_failure_rolls_everything_back_and_returns_500(
        self, authenticated_client, mock_user
    ):
        with patched_repositories(str(mock_user.id), make_template()) as mocks:
            mocks.save_query.side_effect = RuntimeError("boom")

            response = await authenticated_client.post(
                "/solutions", json={"name": "Mi tienda", "template": "ecommerce"}
            )

        assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
        assert "detail" in response.json()

        # S5: everything created under the new solution id is removed.
        solution_id = mocks.save_solution.await_args_list[0].args[0].id
        mocks.delete_queries.assert_awaited_once_with(solution_id)
        mocks.delete_versions.assert_awaited_once_with(solution_id)
        mocks.delete_solution.assert_awaited_once_with(solution_id)
        # The template stays untouched even on the failure path.
        mocks.upsert_template.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_compensation_failure_still_answers_500(
        self, authenticated_client, mock_user
    ):
        with patched_repositories(str(mock_user.id), make_template()) as mocks:
            mocks.save_query.side_effect = RuntimeError("boom")
            mocks.delete_queries.side_effect = RuntimeError("cleanup failed")
            mocks.delete_versions.side_effect = RuntimeError("cleanup failed")
            mocks.delete_solution.side_effect = RuntimeError("cleanup failed")

            response = await authenticated_client.post(
                "/solutions", json={"name": "Mi tienda", "template": "ecommerce"}
            )

        assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
        # One failing cleanup never skips the remaining ones.
        mocks.delete_queries.assert_awaited_once()
        mocks.delete_versions.assert_awaited_once()
        mocks.delete_solution.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_template_longer_than_100_characters_is_422(
        self, authenticated_client, mock_user
    ):
        too_long = "a" * 101

        with patched_repositories(str(mock_user.id), make_template()) as mocks:
            response = await authenticated_client.post(
                "/solutions", json={"name": "Mi tienda", "template": too_long}
            )

        assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        assert any(
            error["loc"][-1] == "template" for error in response.json()["detail"]
        )
        # Rejected at the transport boundary: nothing is read or written.
        mocks.get_template.assert_not_awaited()
        mocks.save_solution.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_template_of_exactly_100_characters_passes_validation(
        self, authenticated_client, mock_user
    ):
        limit_slug = "a" * 100

        with patched_repositories(str(mock_user.id), None) as mocks:
            response = await authenticated_client.post(
                "/solutions", json={"name": "Mi tienda", "template": limit_slug}
            )

        # Accepted by the DTO: it reaches the repository and comes back as 404.
        assert response.status_code == status.HTTP_404_NOT_FOUND
        mocks.get_template.assert_awaited_once_with(limit_slug)

    @pytest.mark.asyncio
    async def test_anonymous_request_is_rejected(self, async_client):
        with patched_repositories(OWNER_ID, make_template()) as mocks:
            response = await async_client.post(
                "/solutions", json={"name": "Mi tienda", "template": "ecommerce"}
            )

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        mocks.save_solution.assert_not_awaited()
        mocks.get_template.assert_not_awaited()


@pytest.mark.unit
class TestCreateSolutionUseCaseTemplateClone:
    """The clone lives in the use case, so it is testable without HTTP."""

    @pytest.mark.asyncio
    async def test_clones_every_version_and_query(self):
        repos = fake_repositories()
        repos.template.get_active_by_slug.return_value = make_template()

        result = await run_use_case(repos, _command())

        assert result.solution.name == "Mi tienda"
        assert result.template_slug == "ecommerce"
        assert result.versions_count == 2
        assert result.queries_count == 3
        assert repos.version.save.await_count == 2
        assert repos.query.save.await_count == 3
        assert result.solution.last_version_saved == (
            repos.version.save.await_args_list[-1].args[0].id
        )
        repos.template.upsert_by_slug.assert_not_awaited()
        repos.solution.delete.assert_not_awaited()
        repos.version.delete_by_solution_id.assert_not_awaited()
        repos.query.delete_by_solution_id.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_invalid_slug_raises_the_domain_error_before_any_write(self):
        repos = fake_repositories()

        with pytest.raises(InvalidTemplateSlug):
            await run_use_case(repos, _command(template="Not A Slug"))

        assert SLUG_PATTERN.pattern == "^[a-z0-9-]+$"
        repos.solution.save.assert_not_awaited()
        repos.template.get_active_by_slug.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_missing_template_raises_missing_with_the_contract_message(self):
        repos = fake_repositories()
        repos.template.get_active_by_slug.return_value = None

        with pytest.raises(Missing) as exc_info:
            await run_use_case(repos, _command())

        assert exc_info.value.msg == TEMPLATE_NOT_FOUND
        repos.solution.save.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_compensation_deletes_children_before_the_solution(self):
        repos = fake_repositories()
        repos.template.get_active_by_slug.return_value = make_template()
        order: list[str] = []
        repos.query.delete_by_solution_id.side_effect = lambda _id: order.append("queries")
        repos.version.delete_by_solution_id.side_effect = lambda _id: order.append("versions")
        repos.solution.delete.side_effect = lambda _id: order.append("solution")
        repos.query.save.side_effect = RuntimeError("boom")

        with pytest.raises(RuntimeError, match="boom"):
            await run_use_case(repos, _command())

        solution_id = repos.solution.save.await_args_list[0].args[0].id
        assert order == ["queries", "versions", "solution"]
        repos.query.delete_by_solution_id.assert_awaited_once_with(solution_id)
        repos.version.delete_by_solution_id.assert_awaited_once_with(solution_id)
        repos.solution.delete.assert_awaited_once_with(solution_id)

    @pytest.mark.asyncio
    async def test_a_failure_while_saving_the_preview_also_compensates(self):
        repos = fake_repositories()
        repos.template.get_active_by_slug.return_value = make_template()
        calls = {"count": 0}

        def save(entity):
            calls["count"] += 1
            if calls["count"] == 2:
                # The insert worked; persisting last_version_saved + preview fails.
                raise RuntimeError("boom")
            return entity

        repos.solution.save.side_effect = save

        with pytest.raises(RuntimeError, match="boom"):
            await run_use_case(repos, _command())

        repos.query.delete_by_solution_id.assert_awaited_once()
        repos.version.delete_by_solution_id.assert_awaited_once()
        repos.solution.delete.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_trailing_newline_slug_is_rejected_at_the_use_case_boundary(self):
        """``re.match('^[a-z0-9-]+$', 'ecommerce\\n')`` matches: the pattern must be
        anchored at the end too, so the use case cannot be reached with a padded
        slug by any caller that skips the HTTP validator.
        """
        repos = fake_repositories()
        repos.template.get_active_by_slug.return_value = make_template()

        with pytest.raises(InvalidTemplateSlug):
            await run_use_case(repos, _command(template="ecommerce\n"))

        repos.template.get_active_by_slug.assert_not_awaited()
        repos.solution.save.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_cancellation_during_the_clone_still_compensates(self):
        """R3/R4: ``CancelledError`` is a ``BaseException`` — the rollback must
        run anyway, or a cancelled request leaves an orphan project behind."""
        repos = fake_repositories()
        repos.template.get_active_by_slug.return_value = make_template()
        repos.query.save.side_effect = asyncio.CancelledError()

        with pytest.raises(asyncio.CancelledError):
            await run_use_case(repos, _command())

        solution_id = repos.solution.save.await_args_list[0].args[0].id
        repos.query.delete_by_solution_id.assert_awaited_once_with(solution_id)
        repos.version.delete_by_solution_id.assert_awaited_once_with(solution_id)
        repos.solution.delete.assert_awaited_once_with(solution_id)

    @pytest.mark.asyncio
    async def test_a_cancelled_task_cleans_up_before_it_finishes(self):
        """The cleanup is shielded: a real task cancellation cannot abort it."""
        repos = fake_repositories()
        repos.template.get_active_by_slug.return_value = make_template()
        clone_started = asyncio.Event()
        never_set = asyncio.Event()

        async def blocked_save(_entity):
            clone_started.set()
            await never_set.wait()

        repos.query.save.side_effect = blocked_save
        task = asyncio.ensure_future(run_use_case(repos, _command()))
        await clone_started.wait()
        task.cancel()

        with pytest.raises(asyncio.CancelledError):
            await task

        repos.query.delete_by_solution_id.assert_awaited_once()
        repos.version.delete_by_solution_id.assert_awaited_once()
        repos.solution.delete.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_an_ambiguous_insert_failure_is_compensated_by_generated_id(self):
        """The write may have persisted even though the re-fetch failed (the real
        repository upserts then re-reads), so the insert is inside the compensated
        region and the id is generated before it."""
        repos = fake_repositories()
        repos.solution.save.side_effect = RuntimeError("re-fetch failed")

        with pytest.raises(RuntimeError, match="re-fetch failed"):
            await run_use_case(repos, _command(template=None))

        attempted_id = repos.solution.save.await_args.args[0].id
        assert ObjectId.is_valid(attempted_id)
        repos.query.delete_by_solution_id.assert_awaited_once_with(attempted_id)
        repos.version.delete_by_solution_id.assert_awaited_once_with(attempted_id)
        repos.solution.delete.assert_awaited_once_with(attempted_id)

    @pytest.mark.asyncio
    async def test_a_compensation_logs_one_warning_with_id_counts_and_error_type(
        self, caplog
    ):
        repos = fake_repositories()
        repos.template.get_active_by_slug.return_value = make_template()
        repos.query.save.side_effect = RuntimeError("boom")

        with caplog.at_level(
            logging.WARNING, logger=USE_CASE_LOGGER
        ), pytest.raises(RuntimeError, match="boom"):
            await run_use_case(repos, _command())

        warnings = [
            record for record in caplog.records if record.levelno == logging.WARNING
        ]
        assert len(warnings) == 1
        message = warnings[0].getMessage()
        solution_id = repos.solution.save.await_args_list[0].args[0].id
        assert solution_id in message
        assert "RuntimeError" in message
        assert "3/3" in message

    @pytest.mark.asyncio
    async def test_a_failing_compensation_is_logged_and_the_original_error_surfaces(self, caplog):
        repos = fake_repositories()
        repos.template.get_active_by_slug.return_value = make_template()
        repos.query.save.side_effect = RuntimeError("boom")
        repos.query.delete_by_solution_id.side_effect = RuntimeError("cleanup failed")
        repos.version.delete_by_solution_id.side_effect = RuntimeError("cleanup failed")
        repos.solution.delete.side_effect = RuntimeError("cleanup failed")

        with caplog.at_level(
            "ERROR", logger="application.use_cases.solution.CreateSolution"
        ), pytest.raises(RuntimeError, match="boom"):
            await run_use_case(repos, _command())

        # The original failure is what reaches the client (500), and every
        # failed cleanup was logged instead of silently swallowed.
        assert "compensation" in caplog.text.lower()
        assert caplog.text.count("cleanup failed") >= 3
        repos.query.delete_by_solution_id.assert_awaited_once()
        repos.version.delete_by_solution_id.assert_awaited_once()
        repos.solution.delete.assert_awaited_once()
