from domain.entities.SolutionPreview import SolutionPreview
from domain.entities.TemplateEntity import (
    TemplateEntity,
    TemplateQuery,
    TemplateSummary,
    TemplateVersion,
)

from .submodel_codec import submodels_to_dict, submodels_to_entity


class TemplateMapper:
    """Stateless mapper between raw dicts, TemplateEntity, and the summary read model.

    The stored diagram graph is the same one ``VersionMapper`` handles and is
    rebuilt/flattened by ``submodel_codec``, so a template version can be cloned
    into a real version document without conversion; a test pins that shape.

    Two read entry points:

    - ``to_entity``: a MongoDB document, already validated when it was written.
    - ``from_dict``: a seed JSON file, validated through ``TemplateEntity.create``.

    A version carries its ``purpose`` and the ``preview`` the seed computed for
    it. The preview is stored, never authored: ``from_dict`` does not read a
    ``preview`` key, so a hand-written value can never reach the collection (S13).
    """

    # ------------------------------------------------------------------ #
    # Read                                                                 #
    # ------------------------------------------------------------------ #

    @staticmethod
    def to_entity(raw: dict) -> TemplateEntity:
        """Convert a stored MongoDB dict to a domain TemplateEntity."""
        return TemplateEntity(
            slug=raw['slug'],
            name=raw['name'],
            description=raw['description'],
            versions=TemplateMapper._versions_to_entity(
                raw.get('versions'), include_preview=True
            ),
            queries=TemplateMapper._queries_to_entity(raw.get('queries')),
            order=raw.get('order', 0),
            is_active=raw.get('is_active', True),
            created_at=raw.get('created_at'),
            updated_at=raw.get('updated_at'),
        )

    @staticmethod
    def from_dict(raw: dict) -> TemplateEntity:
        """Build a TemplateEntity from a plain dict (seed JSON), validating it.

        The raw structure is checked first so a hand-edited file fails with a
        ``ValueError`` naming the missing field and its path instead of a bare
        ``KeyError``/``TypeError`` from the graph codec; the domain model then
        validates the business rules. The seed relies on this to abort before
        writing anything.
        """
        try:
            TemplateMapper._validate_seed_dict(raw)
        except TypeError as exc:
            # A JSON value of the wrong type is a content error for the seed
            # caller, so it leaves this boundary as ValueError like every
            # other invalid file; the TypeError stays an internal detail.
            raise ValueError(str(exc)) from exc

        return TemplateEntity.create(
            slug=raw['slug'],
            name=raw['name'],
            description=raw['description'],
            versions=TemplateMapper._versions_to_entity(
                raw.get('versions'), include_preview=False
            ),
            queries=TemplateMapper._queries_to_entity(raw.get('queries')),
            order=raw.get('order', 0),
            is_active=raw.get('is_active', True),
        )

    @staticmethod
    def to_summary(raw: dict) -> TemplateSummary:
        """Convert an aggregation row (counters, no heavy fields) to a TemplateSummary."""
        return TemplateSummary(
            slug=raw['slug'],
            name=raw['name'],
            description=raw['description'],
            versions_count=int(raw.get('versions_count', 0)),
            queries_count=int(raw.get('queries_count', 0)),
        )

    # ------------------------------------------------------------------ #
    # Write                                                                #
    # ------------------------------------------------------------------ #

    @staticmethod
    def to_persistence(entity: TemplateEntity) -> dict:
        """Convert a domain TemplateEntity to a MongoDB-insertable/upsertable dict.

        No ``_id``: templates are addressed by their unique slug.
        """
        return {
            'slug': entity.slug,
            'name': entity.name,
            'description': entity.description,
            'order': entity.order,
            'is_active': entity.is_active,
            'versions': [
                {
                    'description': version.description,
                    'purpose': version.purpose,
                    'submodels': submodels_to_dict(version.submodels),
                    'preview': (
                        version.preview.to_dict()
                        if version.preview is not None
                        else None
                    ),
                }
                for version in entity.versions
            ],
            'queries': [
                {
                    'full_query': query.full_query,
                    'collections': list(query.collections),
                    'highlighted_words': list(query.highlighted_words),
                }
                for query in entity.queries
            ],
            'created_at': entity.created_at,
            'updated_at': entity.updated_at,
        }

    # ------------------------------------------------------------------ #
    # Raw → domain helpers                                                 #
    # ------------------------------------------------------------------ #

    @staticmethod
    def _validate_seed_dict(raw: object) -> None:
        """Check the JSON structure of a seed file, naming the field and its path.

        Only shape is checked here (presence and types), so the messages point
        at what to fix; ``TemplateEntity.create`` still owns every business rule.
        """
        if not isinstance(raw, dict):
            raise TypeError('Template must be a JSON object')

        for field in ('slug', 'name', 'description'):
            TemplateMapper._require_string(raw, field, '')

        order = raw.get('order', 0)
        if not isinstance(order, int) or isinstance(order, bool):
            raise TypeError('order: must be an integer')

        is_active = raw.get('is_active', True)
        if not isinstance(is_active, bool):
            raise TypeError('is_active: must be true or false')

        versions = raw.get('versions')
        if not isinstance(versions, list):
            raise TypeError('versions: must be a list')
        for index, version in enumerate(versions):
            path = f'versions[{index}]'
            if not isinstance(version, dict):
                raise TypeError(f'{path}: must be an object')
            TemplateMapper._require_string(version, 'description', path)
            # S11: every version explains what is different about it. A blank
            # sentence is a content error, so it names the path like the rest.
            TemplateMapper._require_string(version, 'purpose', path)
            if not version['purpose'].strip():
                raise ValueError(f"{path}: 'purpose' must not be empty")
            TemplateMapper._validate_submodels(version.get('submodels'), f'{path}.submodels')

        queries = raw.get('queries')
        if queries is None:
            return
        if not isinstance(queries, list):
            raise TypeError('queries: must be a list')
        for index, template_query in enumerate(queries):
            path = f'queries[{index}]'
            if not isinstance(template_query, dict):
                raise TypeError(f'{path}: must be an object')
            TemplateMapper._require_string(template_query, 'full_query', path)
            for field in ('collections', 'highlighted_words'):
                value = template_query.get(field)
                if value is not None and not isinstance(value, list):
                    raise TypeError(f'{path}.{field}: must be a list')

    @staticmethod
    def _require(raw: dict, field: str, path: str) -> None:
        if field not in raw:
            raise ValueError(f"{path or 'template'}: missing required field '{field}'")

    @staticmethod
    def _require_string(raw: dict, field: str, path: str) -> None:
        TemplateMapper._require(raw, field, path)
        if not isinstance(raw[field], str):
            raise TypeError(f"{path or 'template'}: '{field}' must be a string")

    @staticmethod
    def _validate_submodels(raw_submodels: object, path: str) -> None:
        if raw_submodels is None:
            return
        if not isinstance(raw_submodels, list):
            raise TypeError(f'{path}: must be a list')
        for index, submodel in enumerate(raw_submodels):
            submodel_path = f'{path}[{index}]'
            if not isinstance(submodel, dict):
                raise TypeError(f'{submodel_path}: must be an object')

            nodes = submodel.get('nodes')
            if nodes is not None:
                if not isinstance(nodes, list):
                    raise TypeError(f'{submodel_path}.nodes: must be a list')
                for node_index, node in enumerate(nodes):
                    TemplateMapper._validate_node(node, f'{submodel_path}.nodes[{node_index}]')

            edges = submodel.get('edges')
            if edges is not None:
                if not isinstance(edges, list):
                    raise TypeError(f'{submodel_path}.edges: must be a list')
                for edge_index, edge in enumerate(edges):
                    TemplateMapper._validate_edge(edge, f'{submodel_path}.edges[{edge_index}]')

    @staticmethod
    def _validate_node(raw_node: object, path: str) -> None:
        if not isinstance(raw_node, dict):
            raise TypeError(f'{path}: must be an object')
        for field in ('id', 'name', 'type'):
            TemplateMapper._require_string(raw_node, field, path)

        position = raw_node.get('position')
        if not isinstance(position, dict):
            raise TypeError(f'{path}.position: must be an object with x and y')
        for axis in ('x', 'y'):
            value = position.get(axis)
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                raise TypeError(f'{path}.position.{axis}: must be a number')

        TemplateMapper._validate_columns(raw_node.get('cols'), f'{path}.cols')

        nested_nodes = raw_node.get('nested_nodes')
        if nested_nodes is not None:
            if not isinstance(nested_nodes, list):
                raise TypeError(f'{path}.nested_nodes: must be a list')
            for index, nested_node in enumerate(nested_nodes):
                TemplateMapper._validate_nested_node(nested_node, f'{path}.nested_nodes[{index}]')

    @staticmethod
    def _validate_nested_node(raw_nested_node: object, path: str) -> None:
        if not isinstance(raw_nested_node, dict):
            raise TypeError(f'{path}: must be an object')
        for field in ('id', 'name'):
            TemplateMapper._require_string(raw_nested_node, field, path)

        TemplateMapper._validate_columns(raw_nested_node.get('cols'), f'{path}.cols')

        nested_nodes = raw_nested_node.get('nested_nodes')
        if nested_nodes is not None:
            if not isinstance(nested_nodes, list):
                raise TypeError(f'{path}.nested_nodes: must be a list')
            for index, child in enumerate(nested_nodes):
                TemplateMapper._validate_nested_node(child, f'{path}.nested_nodes[{index}]')

    @staticmethod
    def _validate_edge(raw_edge: object, path: str) -> None:
        if not isinstance(raw_edge, dict):
            raise TypeError(f'{path}: must be an object')
        for field in ('id', 'source', 'target'):
            TemplateMapper._require_string(raw_edge, field, path)

    @staticmethod
    def _validate_columns(raw_cols: object, path: str) -> None:
        if raw_cols is None:
            return
        if not isinstance(raw_cols, list):
            raise TypeError(f'{path}: must be a list')
        for index, column in enumerate(raw_cols):
            column_path = f'{path}[{index}]'
            if not isinstance(column, dict):
                raise TypeError(f'{column_path}: must be an object')
            for field in ('id', 'name', 'type'):
                TemplateMapper._require_string(column, field, column_path)

    @staticmethod
    def _versions_to_entity(
        raw_versions: list[dict] | None, *, include_preview: bool
    ) -> list[TemplateVersion]:
        """Rebuild the versions of a template.

        ``include_preview`` separates the two entry points: a stored document
        carries the preview the seed wrote, while a seed file must never provide
        one (the seed computes it), so that path leaves it ``None``.
        """
        return [
            TemplateVersion(
                description=raw['description'],
                # Documents written before the purpose existed keep reading (an
                # empty purpose) until the seed runs again; the seed JSON itself
                # is validated above and can never be missing it.
                purpose=raw.get('purpose', ''),
                submodels=submodels_to_entity(raw.get('submodels')),
                preview=(
                    SolutionPreview.from_dict(raw.get('preview'))
                    if include_preview
                    else None
                ),
            )
            for raw in raw_versions or []
        ]

    @staticmethod
    def _queries_to_entity(raw_queries: list[dict] | None) -> list[TemplateQuery]:
        return [
            TemplateQuery(
                full_query=raw['full_query'],
                collections=list(raw.get('collections') or []),
                highlighted_words=list(raw.get('highlighted_words') or []),
            )
            for raw in raw_queries or []
        ]
