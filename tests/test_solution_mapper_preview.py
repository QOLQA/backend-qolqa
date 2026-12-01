"""
Unit tests for how SolutionMapper reads, stores and exposes the solution preview.
"""
import pytest
from bson import ObjectId

from domain.entities.SolutionEntity import SolutionEntity
from domain.entities.SolutionPreview import PreviewEdge, PreviewNode, SolutionPreview
from infra.persistence.mappers import SolutionMapper


def raw_solution(**extra) -> dict:
    return {
        '_id': ObjectId(),
        'name': 'Shop',
        'user_id': '507f1f77bcf86cd799439011',
        'last_version_saved': '507f1f77bcf86cd799439044',
        **extra,
    }


PREVIEW = SolutionPreview(
    nodes=[
        PreviewNode(id='a', x=0, y=0, cols=3, nested_rows=0),
        PreviewNode(id='b', x=400, y=120, cols=2, nested_rows=4, submodel=1),
    ],
    edges=[PreviewEdge(source='a', target='b')],
    total_nodes=2,
)


@pytest.mark.unit
class TestSolutionMapperPreview:

    def test_reads_stored_preview(self):
        entity = SolutionMapper.to_entity(raw_solution(preview=SolutionMapper.preview_to_raw(PREVIEW)))

        assert entity.preview == PREVIEW

    def test_missing_preview_is_none(self):
        entity = SolutionMapper.to_entity(raw_solution())

        assert entity.preview is None

    def test_malformed_preview_is_ignored_instead_of_failing(self):
        entity = SolutionMapper.to_entity(raw_solution(preview={'nodes': [{'id': 'a'}]}))

        assert entity.preview is None
        assert entity.name == 'Shop'

    def test_preview_without_submodel_defaults_to_first_submodel(self):
        stored = {'nodes': [{'id': 'a', 'x': 0, 'y': 0, 'cols': 1, 'nested_rows': 0}], 'edges': [], 'total_nodes': 1}

        entity = SolutionMapper.to_entity(raw_solution(preview=stored))

        assert entity.preview.nodes[0].submodel == 0

    def test_preview_is_written_to_storage(self):
        entity = SolutionEntity(id=str(ObjectId()), name='Shop', user_id='u1', preview=PREVIEW)

        stored = SolutionMapper.to_persistence(entity)['preview']

        assert SolutionMapper.to_entity(raw_solution(preview=stored)).preview == PREVIEW

    def test_response_exposes_preview(self):
        entity = SolutionMapper.to_entity(raw_solution(preview=SolutionMapper.preview_to_raw(PREVIEW)))

        body = SolutionMapper.to_response(entity).model_dump(by_alias=True)

        assert body['preview']['total_nodes'] == 2
        assert body['preview']['edges'] == [{'source': 'a', 'target': 'b'}]
        assert body['preview']['nodes'][1]['submodel'] == 1

    def test_response_without_preview_has_null_preview(self):
        body = SolutionMapper.to_response(SolutionMapper.to_entity(raw_solution())).model_dump(by_alias=True)

        assert body['preview'] is None
