"""The real template files under ``seeds/templates/`` (S2 + S7 + S11 + S13 + S15).

Every JSON shipped in the repository must load through the domain model and be a
real template: a normalized/referenced v1, an embedded/denormalized v2, unique
ids per version, a purpose sentence per version, and queries written the way the
user reads them: one natural-language sentence per query, with the collections it
touches and the words the UI highlights. The ``preview`` of a version is
computed by the seed and never authored, so the files must not carry one.
Parametrizing over the directory means a template added later is guarded by
these tests too.
"""
import json
import re
from collections import Counter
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


# S15: a template query is one sentence the user reads, never a shell snippet.
SHELL_TOKENS = re.compile(r'[${}()\[\];]')
SHELL_KEYWORDS = ('db.', 'ObjectId', 'aggregate', 'findOne', 'updateOne')


def word_pattern(word: str) -> re.Pattern[str]:
    """Match ``word`` as a whole word: ``pedido`` must not match inside ``pedidos``."""
    return re.compile(rf'(?<!\w){re.escape(word)}(?!\w)')


def v2_tables(entity: TemplateEntity) -> set[str]:
    return set(node_names(entity.versions[1]))


def favored_version(entity: TemplateEntity, query) -> str:
    """The S7 split, read from the collections the sentence names.

    ``v2.0`` keeps the related documents as tables of its own, so a query that
    only names those tables is served inside them. A query that names a table
    ``v2.0`` does not have (it was embedded or merged away) has to join separate
    documents: that is the access pattern ``v1.0`` favours.
    """
    return 'v2' if set(query.collections) <= v2_tables(entity) else 'v1'


def split_by_version(entity: TemplateEntity) -> Counter:
    return Counter(favored_version(entity, query) for query in entity.queries)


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
    def test_every_query_is_one_natural_language_sentence(self, path):
        """S15: the user reads the sentence, so the shell syntax must be gone."""
        entity = load_template(path)

        assert entity.queries, f'{path.name}: at least one query is required'
        for template_query in entity.queries:
            sentence = template_query.full_query

            assert sentence == sentence.strip(), f'{path.name}: untrimmed query {sentence!r}'
            assert '\n' not in sentence, f'{path.name}: {sentence!r} must be one line'
            assert sentence.endswith('.') and sentence.count('.') == 1, (
                f'{path.name}: {sentence!r} must be exactly one sentence'
            )
            assert sentence[:1].isupper(), f'{path.name}: {sentence!r} must start a sentence'
            assert len(sentence.split()) >= 5, f'{path.name}: {sentence!r} is not a sentence'
            assert not SHELL_TOKENS.search(sentence), (
                f'{path.name}: {sentence!r} still contains shell syntax'
            )
            for keyword in SHELL_KEYWORDS:
                assert keyword not in sentence, (
                    f'{path.name}: {sentence!r} still mentions {keyword!r}'
                )

    @pytest.mark.parametrize('path', SEED_FILES, ids=lambda path: path.name)
    def test_query_collections_are_tables_of_a_version(self, path):
        entity = load_template(path)
        tables = set(node_names(entity.versions[0])) | v2_tables(entity)

        for template_query in entity.queries:
            collections = template_query.collections

            assert collections, f'{path.name}: a query must name its collections'
            assert len(collections) == len(set(collections)), (
                f'{path.name}: {collections} repeats a collection'
            )
            assert set(collections) <= tables, (
                f'{path.name}: query collection outside the model '
                f'({sorted(set(collections) - tables)})'
            )

    @pytest.mark.parametrize('path', SEED_FILES, ids=lambda path: path.name)
    def test_queries_favour_both_versions(self, path):
        """S7: each template must show queries that fit v1 and queries that fit v2."""
        entity = load_template(path)
        split = split_by_version(entity)

        assert split['v1'] >= 1, f'{path.name}: no query needs the normalized v1 ({dict(split)})'
        assert split['v2'] >= 1, f'{path.name}: no query uses the embedded v2 ({dict(split)})'
        assert split['v1'] + split['v2'] == len(entity.queries)

    @pytest.mark.parametrize('path', SEED_FILES, ids=lambda path: path.name)
    def test_highlighted_words_are_words_of_their_sentence(self, path):
        entity = load_template(path)

        for template_query in entity.queries:
            words = template_query.highlighted_words

            assert words, f'{path.name}: every query highlights its key words'
            assert len(words) == len(set(words)), f'{path.name}: {words} repeats a word'
            for word in words:
                assert ' ' not in word, f'{path.name}: {word!r} is not a single word'
                assert word_pattern(word).search(template_query.full_query), (
                    f'{path.name}: {word!r} is not a word of {template_query.full_query!r}'
                )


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
        split = split_by_version(entity)

        assert len(entity.queries) == 6
        # v2.0: order detail, dispatch board and a customer's orders are answered
        # by the embedded order document.
        assert split['v2'] == 3, f'the embedded v2 must answer three reads, got {dict(split)}'
        # v1.0: products, order_items and payments stay separate, so these join.
        assert split['v1'] == 3, f'the normalized v1 must answer three reads, got {dict(split)}'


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
        split = split_by_version(entity)

        assert len(entity.queries) == 5
        # v2.0: the booking detail and the destination page come from one document.
        assert split['v2'] == 2, f'the embedded v2 must answer two reads, got {dict(split)}'
        # v1.0: the two joins plus packages, which v2.0 only keeps as a snapshot.
        assert split['v1'] == 3, f'the normalized v1 must answer three reads, got {dict(split)}'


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
        split = split_by_version(entity)

        assert len(entity.queries) == 6
        # v2.0: article page, comment thread and category landing, one document each.
        assert split['v2'] == 3, f'the embedded v2 must answer three reads, got {dict(split)}'
        # v1.0: authors and post_tags stay separate, so these three join.
        assert split['v1'] == 3, f'the normalized v1 must answer three reads, got {dict(split)}'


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
        split = split_by_version(entity)

        assert len(entity.queries) == 6
        # v2.0: two order reads and the customer history live in one document.
        assert split['v2'] == 3, f'the embedded v2 must answer three reads, got {dict(split)}'
        # v1.0: order_items and tables stay separate, so these join or write there.
        assert split['v1'] == 3, f'the normalized v1 must answer three reads, got {dict(split)}'
