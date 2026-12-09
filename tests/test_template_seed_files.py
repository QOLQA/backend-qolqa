"""The real template files under ``seeds/templates/`` (S2 + S7 + S11 + S13).

Every JSON shipped in the repository must load through the domain model and be a
real template: a normalized/referenced v1, an embedded/denormalized v2, unique
ids per version, a purpose sentence per version, and queries that fit the model.
The ``preview`` of a version is computed by the seed and never authored, so the
files must not carry one. Parametrizing over the directory means a template
added later is guarded by these tests too.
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
    def test_every_version_states_its_purpose(self, path):
        entity = load_template(path)
        first, second = entity.versions

        for version in entity.versions:
            assert version.purpose, f'{path.name}: {version.description} has no purpose'
            assert version.purpose == version.purpose.strip()
            assert len(version.purpose) >= 20, 'the purpose must be a real sentence'
            assert version.purpose != version.description

        assert first.purpose != second.purpose, f'{path.name}: both versions explain the same thing'

    @pytest.mark.parametrize('path', SEED_FILES, ids=lambda path: path.name)
    def test_the_files_never_hand_write_a_preview(self, path):
        """S13: the seed computes it, so the JSON has no ``preview`` key."""
        raw = json.loads(path.read_text(encoding='utf-8'))

        for index, version in enumerate(raw['versions']):
            assert 'preview' not in version, f'{path.name}: versions[{index}] must not set preview'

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


@pytest.mark.unit
class TestTravelAgencyTemplate:
    """The travel-agency content required by S7."""

    @pytest.fixture
    def entity(self) -> TemplateEntity:
        return load_template(SEEDS_DIR / 'travel-agency.json')

    def test_has_the_spec_metadata(self, entity):
        assert entity.slug == 'travel-agency'
        assert entity.name == 'Agencia de turismo'
        assert entity.description == 'Paquetes, destinos, reservas y clientes'
        assert entity.order == 2
        assert entity.is_active is True

    def test_v1_is_normalized_with_separate_joined_collections(self, entity):
        normalized = entity.versions[0]

        assert normalized.description == 'project v1.0'
        assert set(node_names(normalized)) == {
            'customers',
            'bookings',
            'packages',
            'destinations',
            'payments',
        }
        assert not has_nested_nodes(normalized)
        assert len(edges(normalized)) == 4
        assert {edge.cardinality for edge in edges(normalized)} == {'1 ... N'}

    def test_v2_embeds_package_customer_and_payment_snapshots(self, entity):
        denormalized = entity.versions[1]

        assert denormalized.description == 'project v2.0'
        assert set(node_names(denormalized)) == {'bookings', 'customers', 'destinations'}
        assert not edges(denormalized)

        by_name = {node.name: node for node in nodes(denormalized)}
        bookings = by_name['bookings']
        customers = by_name['customers']
        destinations = by_name['destinations']

        embedded = {nested.name: nested for nested in bookings.nested_nodes}
        assert set(embedded) == {'package_snapshot', 'customer', 'payment', 'travelers'}
        snapshot_columns = {column.name for column in embedded['package_snapshot'].cols}
        assert {'package_id', 'code', 'package_name', 'destination_name'} <= snapshot_columns
        assert embedded['package_snapshot'].cardinality == '1 ... 1'
        assert embedded['travelers'].cardinality == '1 ... N'

        featured = {nested.name: nested for nested in destinations.nested_nodes}
        assert set(featured) == {'featured_packages'}
        assert [child.name for child in featured['featured_packages'].nested_nodes] == ['hotel']
        assert {column.name for column in featured['featured_packages'].cols} >= {
            'package_id',
            'package_name',
        }

        assert {nested.name for nested in customers.nested_nodes} == {'recent_bookings'}

    def test_ships_five_queries_split_between_both_versions(self, entity):
        assert len(entity.queries) == 5

        joined = [q for q in entity.queries if len(q.collections) > 1]
        bookings_only = [q for q in entity.queries if q.collections == ['bookings']]
        destinations_only = [q for q in entity.queries if q.collections == ['destinations']]
        packages_only = [q for q in entity.queries if q.collections == ['packages']]

        assert len(joined) == 2, 'v1-favouring reads must join separate documents'
        assert len(bookings_only) == 1, 'v2-favouring reads must stay inside bookings'
        assert len(destinations_only) == 1, 'v2-favouring reads must stay inside destinations'
        assert len(packages_only) == 1, 'updating a package is a single write in v1'


@pytest.mark.unit
class TestBlogCmsTemplate:
    """The blog-cms content required by S7."""

    @pytest.fixture
    def entity(self) -> TemplateEntity:
        return load_template(SEEDS_DIR / 'blog-cms.json')

    def test_has_the_spec_metadata(self, entity):
        assert entity.slug == 'blog-cms'
        assert entity.name == 'Blog / CMS'
        assert entity.description == 'Autores, publicaciones, categorías y comentarios'
        assert entity.order == 3
        assert entity.is_active is True

    def test_v1_is_normalized_with_separate_joined_collections(self, entity):
        normalized = entity.versions[0]

        assert normalized.description == 'project v1.0'
        assert set(node_names(normalized)) == {
            'users',
            'categories',
            'posts',
            'comments',
            'tags',
            'post_tags',
        }
        assert not has_nested_nodes(normalized)
        assert len(edges(normalized)) == 6
        assert {edge.cardinality for edge in edges(normalized)} == {'1 ... N'}

    def test_v2_embeds_author_category_tags_and_recent_comments(self, entity):
        denormalized = entity.versions[1]

        assert denormalized.description == 'project v2.0'
        assert set(node_names(denormalized)) == {'posts', 'comments', 'categories'}
        assert not edges(denormalized)

        by_name = {node.name: node for node in nodes(denormalized)}
        posts = by_name['posts']
        comments = by_name['comments']
        categories = by_name['categories']

        embedded = {nested.name: nested for nested in posts.nested_nodes}
        assert set(embedded) == {'author', 'category', 'tags', 'recent_comments'}
        recent_columns = {column.name for column in embedded['recent_comments'].cols}
        assert {'comment_id', 'author_name', 'body', 'created_at'} <= recent_columns
        assert embedded['recent_comments'].cardinality == '1 ... N'
        assert embedded['author'].cardinality == '1 ... 1'

        assert [nested.name for nested in comments.nested_nodes] == ['author', 'replies']
        assert [nested.name for nested in categories.nested_nodes] == ['top_posts']

    def test_ships_six_queries_split_between_both_versions(self, entity):
        assert len(entity.queries) == 6

        joined = [q for q in entity.queries if len(q.collections) > 1]
        posts_only = [q for q in entity.queries if q.collections == ['posts']]
        comments_only = [q for q in entity.queries if q.collections == ['comments']]
        categories_only = [q for q in entity.queries if q.collections == ['categories']]

        assert len(joined) == 3, 'v1-favouring reads must join separate documents'
        assert len(posts_only) == 1, 'v2 renders the article page from one document'
        assert len(comments_only) == 1, 'v2 keeps the comment thread with its author'
        assert len(categories_only) == 1, 'v2 renders the category landing from one document'


@pytest.mark.unit
class TestRestaurantTemplate:
    """The restaurant content required by S7."""

    @pytest.fixture
    def entity(self) -> TemplateEntity:
        return load_template(SEEDS_DIR / 'restaurant.json')

    def test_has_the_spec_metadata(self, entity):
        assert entity.slug == 'restaurant'
        assert entity.name == 'Restaurante'
        assert entity.description == 'Menú, mesas, pedidos y clientes'
        assert entity.order == 4
        assert entity.is_active is True

    def test_v1_is_normalized_with_separate_joined_collections(self, entity):
        normalized = entity.versions[0]

        assert normalized.description == 'project v1.0'
        assert set(node_names(normalized)) == {
            'customers',
            'tables',
            'orders',
            'order_items',
            'dishes',
        }
        assert not has_nested_nodes(normalized)
        assert len(edges(normalized)) == 4
        assert {edge.cardinality for edge in edges(normalized)} == {'1 ... N'}

    def test_v2_embeds_customer_table_and_dish_snapshots(self, entity):
        denormalized = entity.versions[1]

        assert denormalized.description == 'project v2.0'
        assert set(node_names(denormalized)) == {'orders', 'dishes', 'customers'}
        assert not edges(denormalized)

        by_name = {node.name: node for node in nodes(denormalized)}
        orders = by_name['orders']
        dishes = by_name['dishes']
        customers = by_name['customers']

        embedded = {nested.name: nested for nested in orders.nested_nodes}
        assert set(embedded) == {'customer', 'table', 'items'}
        item_columns = {column.name for column in embedded['items'].cols}
        assert {'dish_id', 'dish_name', 'unit_price', 'quantity'} <= item_columns
        assert embedded['items'].cardinality == '1 ... N'
        assert embedded['table'].cardinality == '1 ... 1'

        assert [nested.name for nested in dishes.nested_nodes] == ['recent_sales']
        assert [nested.name for nested in customers.nested_nodes] == ['last_orders']

    def test_ships_six_queries_split_between_both_versions(self, entity):
        assert len(entity.queries) == 6

        joined = [q for q in entity.queries if len(q.collections) > 1]
        orders_only = [q for q in entity.queries if q.collections == ['orders']]
        customers_only = [q for q in entity.queries if q.collections == ['customers']]
        dishes_only = [q for q in entity.queries if q.collections == ['dishes']]

        assert len(joined) == 2, 'v1-favouring reads must join separate documents'
        assert len(orders_only) == 2, 'v2-favouring reads must stay inside orders'
        assert len(customers_only) == 1, 'v2 keeps a customer history with its orders'
        assert len(dishes_only) == 1, 'updating a dish is a single write in v1'
