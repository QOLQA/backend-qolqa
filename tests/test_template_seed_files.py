"""The real template files under ``seeds/templates/`` (S2 + S7).

Every JSON shipped in the repository must load through the domain model and be a
real template: a normalized/referenced v1, an embedded/denormalized v2, unique
ids per version, and queries that fit the model. Parametrizing over the
directory means a template added later (T5) is guarded by these tests too.
"""
import json
from pathlib import Path

import pytest

from domain.entities.TemplateEntity import TemplateEntity
from infra.persistence.mappers import TemplateMapper

SEEDS_DIR = Path(__file__).resolve().parent.parent / 'seeds' / 'templates'
SEED_FILES = sorted(SEEDS_DIR.glob('*.json'))


def load_template(path: Path) -> TemplateEntity:
    return TemplateMapper.from_dict(json.loads(path.read_text(encoding='utf-8')))


def nodes(version) -> list:
    return [node for submodel in version.submodels for node in submodel.nodes]


def edges(version) -> list:
    return [edge for submodel in version.submodels for edge in submodel.edges]


def node_names(version) -> list[str]:
    return [node.name for node in nodes(version)]


def has_nested_nodes(version) -> bool:
    return any(node.nested_nodes for node in nodes(version))


@pytest.mark.unit
class TestSeedDirectory:
    def test_the_directory_has_template_files(self):
        assert SEED_FILES, f'no template JSON files in {SEEDS_DIR}'


@pytest.mark.unit
class TestEveryTemplateFile:
    """Properties every shipped template must satisfy."""

    @pytest.mark.parametrize('path', SEED_FILES, ids=lambda path: path.name)
    def test_loads_through_the_domain_mapper(self, path):
        entity = load_template(path)

        assert isinstance(entity, TemplateEntity)
        assert entity.slug == path.stem
        assert entity.name.strip()
        assert entity.description.strip()
        assert isinstance(entity.order, int)
        assert isinstance(entity.is_active, bool)

    @pytest.mark.parametrize('path', SEED_FILES, ids=lambda path: path.name)
    def test_ships_two_contrasting_versions(self, path):
        entity = load_template(path)

        assert len(entity.versions) == 2
        first, second = entity.versions
        assert first.description.endswith('v1.0')
        assert second.description.endswith('v2.0')
        assert first.description != second.description
        assert first.submodels != second.submodels
        # S7: v1 is normalized/referenced, v2 embeds documents.
        assert edges(first), f'{path.name}: v1 must join separate documents with edges'
        assert has_nested_nodes(second), f'{path.name}: v2 must embed documents as nested nodes'

    @pytest.mark.parametrize('path', SEED_FILES, ids=lambda path: path.name)
    def test_every_version_has_unique_ids_and_consistent_edges(self, path):
        entity = load_template(path)

        for version in entity.versions:
            node_ids = [node.id for node in nodes(version)]
            edge_ids = [edge.id for edge in edges(version)]

            assert node_ids, f'{path.name}: {version.description} has no nodes'
            assert len(node_ids) == len(set(node_ids)), f'{path.name}: duplicate node id'
            assert len(edge_ids) == len(set(edge_ids)), f'{path.name}: duplicate edge id'

            for edge in edges(version):
                assert edge.source in node_ids, f'{path.name}: dangling edge source'
                assert edge.target in node_ids, f'{path.name}: dangling edge target'

            for node in nodes(version):
                assert node.id and node.name and node.type
                assert isinstance(node.position.x, (int, float))
                assert isinstance(node.position.y, (int, float))
                for column in node.cols:
                    assert column.id and column.name and column.type

    @pytest.mark.parametrize('path', SEED_FILES, ids=lambda path: path.name)
    def test_queries_fit_the_model(self, path):
        entity = load_template(path)
        model = set(node_names(entity.versions[0])) | set(node_names(entity.versions[1]))

        assert entity.queries, f'{path.name}: at least one query is required'
        for template_query in entity.queries:
            assert template_query.full_query.strip()
            assert template_query.collections, f'{path.name}: a query must name its collections'
            assert set(template_query.collections) <= model, (
                f'{path.name}: query collection outside the model '
                f'({sorted(set(template_query.collections) - model)})'
            )
            assert template_query.highlighted_words
            for word in template_query.highlighted_words:
                assert word in template_query.full_query, f'{path.name}: {word!r} is not in the query'


@pytest.mark.unit
class TestEcommerceTemplate:
    """The ecommerce content required by S1/S7."""

    @pytest.fixture
    def entity(self) -> TemplateEntity:
        return load_template(SEEDS_DIR / 'ecommerce.json')

    def test_has_the_spec_metadata(self, entity):
        assert entity.slug == 'ecommerce'
        assert entity.name == 'E-commerce simple'
        assert entity.description == 'Productos, clientes, pedidos y pagos'
        assert entity.order == 1
        assert entity.is_active is True

    def test_v1_is_normalized_with_separate_joined_collections(self, entity):
        normalized = entity.versions[0]

        assert normalized.description == 'project v1.0'
        assert set(node_names(normalized)) == {
            'customers',
            'products',
            'orders',
            'order_items',
            'payments',
        }
        assert not has_nested_nodes(normalized)
        assert len(edges(normalized)) == 4
        assert {edge.cardinality for edge in edges(normalized)} == {'1 ... N'}

    def test_v2_embeds_items_customer_and_payment(self, entity):
        denormalized = entity.versions[1]

        assert denormalized.description == 'project v2.0'
        assert set(node_names(denormalized)) == {'orders', 'customers'}
        assert not edges(denormalized)

        orders, customers = nodes(denormalized)
        embedded = {nested.name: nested for nested in orders.nested_nodes}
        assert set(embedded) == {'items', 'customer', 'payment'}

        item_columns = {column.name for column in embedded['items'].cols}
        assert {'product_id', 'product_name', 'unit_price', 'quantity'} <= item_columns
        assert embedded['items'].cardinality == '1 ... N'

        customer_columns = {column.name for column in embedded['customer'].cols}
        assert {'customer_id', 'full_name', 'email'} <= customer_columns
        assert [nested.name for nested in embedded['customer'].nested_nodes] == ['shipping_address']

        assert [nested.name for nested in customers.nested_nodes] == ['addresses']

    def test_ships_six_queries_split_between_both_versions(self, entity):
        assert len(entity.queries) == 6

        orders_only = [q for q in entity.queries if q.collections == ['orders']]
        other_collections = [q for q in entity.queries if q.collections != ['orders']]

        assert len(orders_only) == 3, 'v2-favouring reads must stay inside orders'
        assert len(other_collections) == 3, 'v1-favouring queries must touch separate collections'
