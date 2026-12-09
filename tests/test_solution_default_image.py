"""Default `src_img` for solutions must be an empty string.

The Next.js image optimizer downloads every `src_img` URL; the legacy
`http://unknown.es` placeholder is unresolvable, so the optimizer fails
(`upstream image response failed for http://unknown.es/ 436`) and breaks the
solution view. New solutions therefore default to `""` (still `str`, so the
API contract shape does not change).

Already-stored documents are NOT migrated: the frontend treats the legacy
placeholder as "no image", so the mapper must return whatever is stored.
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from bson import ObjectId
from fastapi import status

from application.dtos.solution.commands import (
    CreateSolutionCommand,
    UpdateSolutionCommand,
)
from application.dtos.solution.results import CreateSolutionResult
from application.dtos.solution.SolutionRequest import (
    SolutionCreateRequest as ApplicationSolutionCreateRequest,
)
from application.use_cases.solution.CreateSolution import create_solution
from application.use_cases.solution.UpdateSolution import update_solution
from domain.entities.SolutionEntity import SolutionEntity
from domain.entities.VersionEntity import VersionEntity
from infra.persistence.documents.SolutionDocument import SolutionDocument
from infra.persistence.mappers.SolutionMapper import SolutionMapper
from infra.presentation.dtos.solution.request import (
    SolutionCreateRequest,
    SolutionPartialUpdateRequest,
)

OWNER_ID = "6b09c552ff7a9c76e52aa22a"
LEGACY_PLACEHOLDER = "http://unknown.es"
EXPLICIT_IMAGE = "https://cdn.example.com/solution.png"


def _new_solution(src_img: str | None = None) -> SolutionEntity:
    """Build a solution, optionally with an explicit image."""
    kwargs = {} if src_img is None else {"src_img": src_img}
    return SolutionEntity(
        id=str(ObjectId()),
        name="Existing Solution",
        user_id=OWNER_ID,
        last_version_saved="v1",
        **kwargs,
    )


def _repositories() -> SimpleNamespace:
    """Repository-level doubles for the create use case (never Motor level).

    ``create_solution`` also creates the two empty default versions, and
    ``create_version`` re-reads the solution to check ownership, so the solution
    double answers any id with an owned entity.
    """
    solution_repo = AsyncMock()
    solution_repo.save = AsyncMock(side_effect=lambda entity: entity)
    solution_repo.get_by_id = AsyncMock(
        side_effect=lambda solution_id: SolutionEntity(
            id=solution_id, name="Mi Solución", user_id=OWNER_ID
        )
    )
    version_repo = AsyncMock()
    version_repo.save = AsyncMock(side_effect=lambda entity: entity)
    query_repo = AsyncMock()
    query_repo.save = AsyncMock(side_effect=lambda entity: entity)
    template_repo = AsyncMock()
    return SimpleNamespace(
        solution=solution_repo,
        version=version_repo,
        query=query_repo,
        template=template_repo,
    )


@pytest.mark.unit
class TestCreateSolutionDefaultImage:
    """Creating a solution without src_img must store and return ''."""

    @pytest.mark.asyncio
    async def test_create_without_src_img_stores_and_returns_empty_string(self):
        repos = _repositories()

        result = await create_solution(
            repos.solution,
            CreateSolutionCommand(name="Mi Solución", user_id=OWNER_ID),
            repos.version,
            repos.query,
            repos.template,
        )
        entity = result.solution

        assert entity.src_img == ""
        # The document actually handed to MongoDB (via the mapper) is empty too.
        assert SolutionMapper.to_persistence(entity)["src_img"] == ""
        assert repos.solution.save.await_args_list[0].args[0].src_img == ""

    @pytest.mark.asyncio
    async def test_create_keeps_explicit_src_img(self):
        repos = _repositories()

        result = await create_solution(
            repos.solution,
            CreateSolutionCommand(
                name="Mi Solución",
                user_id=OWNER_ID,
                src_img=EXPLICIT_IMAGE,
            ),
            repos.version,
            repos.query,
            repos.template,
        )
        entity = result.solution

        assert entity.src_img == EXPLICIT_IMAGE
        assert SolutionMapper.to_persistence(entity)["src_img"] == EXPLICIT_IMAGE


@pytest.mark.unit
class TestSolutionMapperDefaultImage:
    """The mapper defaults a missing src_img to '' and never rewrites stored values."""

    def test_missing_src_img_maps_to_empty_string(self):
        entity = SolutionMapper.to_entity(
            {"_id": ObjectId(), "name": "Sin imagen", "user_id": OWNER_ID}
        )

        assert entity.src_img == ""

    def test_explicit_src_img_is_preserved(self):
        entity = SolutionMapper.to_entity(
            {
                "_id": ObjectId(),
                "name": "Con imagen",
                "user_id": OWNER_ID,
                "src_img": EXPLICIT_IMAGE,
            }
        )

        assert entity.src_img == EXPLICIT_IMAGE

    def test_stored_legacy_placeholder_is_not_migrated(self):
        entity = SolutionMapper.to_entity(
            {
                "_id": ObjectId(),
                "name": "Legacy",
                "user_id": OWNER_ID,
                "src_img": LEGACY_PLACEHOLDER,
            }
        )

        assert entity.src_img == LEGACY_PLACEHOLDER


@pytest.mark.unit
class TestSolutionImageDefaults:
    """Every layer that materialises a new solution defaults src_img to ''."""

    def test_presentation_create_request_defaults_to_empty_string(self):
        assert SolutionCreateRequest(name="Sin imagen").src_img == ""

    def test_application_create_request_defaults_to_empty_string(self):
        assert ApplicationSolutionCreateRequest(name="Sin imagen").src_img == ""

    def test_create_request_keeps_explicit_src_img(self):
        request = SolutionCreateRequest(name="Con imagen", src_img=EXPLICIT_IMAGE)

        assert request.src_img == EXPLICIT_IMAGE

    def test_create_command_defaults_to_empty_string(self):
        assert CreateSolutionCommand(name="Sin imagen").src_img == ""

    def test_entity_factory_defaults_to_empty_string(self):
        entity = SolutionEntity.create(
            id=str(ObjectId()), name="Sin imagen", user_id=OWNER_ID
        )

        assert entity.src_img == ""

    def test_entity_dataclass_default_is_empty_string(self):
        entity = SolutionEntity(id=str(ObjectId()), name="Sin imagen", user_id=OWNER_ID)

        assert entity.src_img == ""

    def test_solution_document_defaults_to_empty_string(self):
        document = SolutionDocument(_id=ObjectId(), name="Sin imagen", user_id=OWNER_ID)

        assert document.src_img == ""


@pytest.mark.unit
class TestPartialUpdateImagePreserved:
    """The new default must not blank images on partial updates."""

    def test_partial_update_without_src_img_stays_none(self):
        assert SolutionPartialUpdateRequest().src_img is None

    @pytest.mark.asyncio
    async def test_update_without_src_img_keeps_stored_image(self):
        entity = _new_solution(EXPLICIT_IMAGE)
        mock_repo = AsyncMock()
        mock_repo.get_by_id = AsyncMock(return_value=entity)
        mock_repo.save = AsyncMock(side_effect=lambda saved: saved)

        updated = await update_solution(
            mock_repo,
            entity.id,
            UpdateSolutionCommand(name="Renombrada"),
            OWNER_ID,
        )

        assert updated.name == "Renombrada"
        assert updated.src_img == EXPLICIT_IMAGE


@pytest.mark.integration
class TestPostSolutionsImageContract:
    """POST /solutions returns '' when the client omits src_img."""

    @staticmethod
    def _create_side_effect(captured: dict):
        async def _create_solution(
            _repository, command, _version_repository, _query_repository, _template_repository
        ):
            captured["command"] = command
            solution = SolutionEntity.create(
                id=str(ObjectId()),
                name=command.name,
                user_id=command.user_id,
                last_version_saved=command.last_version_saved,
                src_img=command.src_img,
            )
            # The endpoint consumes the use-case result, which carries the clone
            # counters; without a template they stay out of the response.
            return CreateSolutionResult(
                solution=solution,
                versions_count=2,
                queries_count=0,
            )

        return _create_solution

    async def _post(self, client, auth_headers, payload):
        captured: dict = {}

        async def _create_version(_version_repo, _solution_repo, command):
            # Like the real use case: the version belongs to the solution in the command
            return VersionEntity(
                id=str(ObjectId()),
                description=command.description,
                solution_id=command.solution_id,
                submodels=[],
            )

        with patch(
            "infra.presentation.routers.solution.create_solution",
            new=self._create_side_effect(captured),
        ), patch(
            "infra.presentation.routers.solution.create_version",
            new=_create_version,
        ), patch(
            "infra.persistence.repositories.SolutionRepositoryImpl.save",
            new_callable=AsyncMock,
        ) as mock_save:
            mock_save.side_effect = lambda entity: entity
            response = await client.post("/solutions", json=payload, headers=auth_headers)

        return response, captured

    @pytest.mark.asyncio
    async def test_post_without_src_img_returns_empty_string(
        self, authenticated_client, auth_headers
    ):
        response, captured = await self._post(
            authenticated_client, auth_headers, {"name": "Sin imagen"}
        )

        assert response.status_code == status.HTTP_201_CREATED
        body = response.json()
        assert captured["command"].src_img == ""
        assert body["src_img"] == ""
        # The response still carries the field, and it is still a string.
        assert isinstance(body["src_img"], str)

    @pytest.mark.asyncio
    async def test_post_with_explicit_src_img_keeps_it(
        self, authenticated_client, auth_headers
    ):
        response, captured = await self._post(
            authenticated_client,
            auth_headers,
            {"name": "Con imagen", "src_img": EXPLICIT_IMAGE},
        )

        assert response.status_code == status.HTTP_201_CREATED
        assert captured["command"].src_img == EXPLICIT_IMAGE
        assert response.json()["src_img"] == EXPLICIT_IMAGE
