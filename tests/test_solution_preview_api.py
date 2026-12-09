"""Persistence mapping and API exposure of the solution preview (#63)."""
from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

import pytest
from bson import ObjectId
from fastapi import status

from domain.entities.SolutionEntity import SolutionEntity
from domain.entities.SolutionPreview import PreviewEdge, PreviewNode, SolutionPreview
from infra.persistence.mappers import SolutionMapper

PREVIEW = SolutionPreview(
    nodes=[
        PreviewNode(id="a", x=0.0, y=0.0, submodel=0, cols=3, nested_rows=2),
        PreviewNode(id="b", x=300.0, y=40.0, submodel=1, cols=1, nested_rows=0),
    ],
    edges=[PreviewEdge(source="a", target="b")],
    total_nodes=2,
)


def raw_solution(**extra) -> dict:
    return {
        "_id": ObjectId(),
        "name": "Shop",
        "user_id": "user-1",
        "last_version_saved": "ver-1",
        "src_img": "",
        **extra,
    }


class TestSolutionMapperPreview:
    def test_stored_preview_is_read_into_the_entity(self):
        entity = SolutionMapper.to_entity(raw_solution(preview=PREVIEW.to_dict()))

        assert entity.preview == PREVIEW

    def test_solution_without_preview_field_maps_to_none(self):
        assert SolutionMapper.to_entity(raw_solution()).preview is None

    def test_malformed_stored_preview_maps_to_none(self):
        entity = SolutionMapper.to_entity(raw_solution(preview={"nodes": "broken"}))

        assert entity.preview is None

    def test_persistence_writes_the_preview(self):
        entity = SolutionEntity(id=str(ObjectId()), name="Shop", user_id="u", preview=PREVIEW)

        assert SolutionMapper.to_persistence(entity)["preview"] == PREVIEW.to_dict()

    def test_persistence_writes_none_without_preview(self):
        entity = SolutionEntity(id=str(ObjectId()), name="Shop", user_id="u")

        assert SolutionMapper.to_persistence(entity)["preview"] is None

    def test_response_exposes_the_preview(self):
        entity = SolutionEntity(id=str(ObjectId()), name="Shop", user_id="u", preview=PREVIEW)

        response = SolutionMapper.to_response(entity).model_dump(by_alias=True)

        assert response["preview"] == PREVIEW.to_dict()
        assert response["src_img"] == ""


@pytest.mark.integration
class TestListSolutionsPreview:
    @pytest.mark.asyncio
    async def test_list_returns_preview_or_null(self, authenticated_client, mock_user):
        user_id = str(mock_user.id)
        with_preview = SolutionEntity(
            id=str(ObjectId()),
            name="With preview",
            user_id=user_id,
            last_version_saved="ver-1",
            last_updated_at=datetime.now(UTC),
            preview=PREVIEW,
        )
        without_preview = SolutionEntity(
            id=str(ObjectId()),
            name="Legacy",
            user_id=user_id,
            src_img="https://example.com/old.png",
        )

        with patch(
            "infra.persistence.repositories.SolutionRepositoryImpl.get_all_for_user",
            new_callable=AsyncMock,
        ) as mock_list:
            mock_list.return_value = [with_preview, without_preview]

            response = await authenticated_client.get("/solutions")

        assert response.status_code == status.HTTP_200_OK
        first, second = response.json()
        assert first["preview"] == PREVIEW.to_dict()
        assert first["versions"] == []
        assert second["preview"] is None
        assert second["src_img"] == "https://example.com/old.png"

    @pytest.mark.asyncio
    async def test_list_requires_authentication(self, client):
        response = client.get("/solutions")

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
