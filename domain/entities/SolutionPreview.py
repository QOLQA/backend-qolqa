"""Lightweight, structure-only summary of a version's diagram.

The frontend draws project thumbnails from it, so it carries positions and
row counts but never column names or types. It is built when a version is
saved and stored on the solution, so listing solutions never reads schemas.
"""
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

MAX_PREVIEW_NODES = 100
MAX_PREVIEW_EDGES = 150


def _read(item: Any, key: str, default: Any = None) -> Any:
    """Read ``key`` from a dataclass or from the plain dict Mongo returns."""
    if isinstance(item, Mapping):
        return item.get(key, default)
    return getattr(item, key, default)


def _count_nested_rows(nested_nodes: Iterable[Any] | None) -> int:
    """Rows drawn for embedded documents: one header plus its columns, recursively."""
    rows = 0
    for nested in nested_nodes or []:
        rows += 1 + len(_read(nested, 'cols') or [])
        rows += _count_nested_rows(_read(nested, 'nested_nodes'))
    return rows


@dataclass(frozen=True)
class PreviewNode:
    """A table of the thumbnail: where it is and how many rows it has."""

    id: str
    x: float
    y: float
    submodel: int
    cols: int
    nested_rows: int

    @property
    def size(self) -> int:
        return self.cols + self.nested_rows


@dataclass(frozen=True)
class PreviewEdge:
    """A relationship line between two tables of the thumbnail."""

    source: str
    target: str


@dataclass(frozen=True)
class SolutionPreview:
    """Value object: the thumbnail data of one version.

    ``total_nodes`` counts every table of the version, so the client can tell
    how many were left out when the preview was capped.
    """

    nodes: list[PreviewNode] = field(default_factory=list)
    edges: list[PreviewEdge] = field(default_factory=list)
    total_nodes: int = 0

    @classmethod
    def from_submodels(cls, submodels: Iterable[Any]) -> 'SolutionPreview':
        """Build the preview of a version from its submodels."""
        nodes: list[PreviewNode] = []
        raw_edges: list[PreviewEdge] = []

        for index, submodel in enumerate(submodels or []):
            for node in _read(submodel, 'nodes') or []:
                position = _read(node, 'position') or {}
                nodes.append(
                    PreviewNode(
                        id=str(_read(node, 'id')),
                        x=float(_read(position, 'x', 0) or 0),
                        y=float(_read(position, 'y', 0) or 0),
                        submodel=index,
                        cols=len(_read(node, 'cols') or []),
                        nested_rows=_count_nested_rows(_read(node, 'nested_nodes')),
                    )
                )
            for edge in _read(submodel, 'edges') or []:
                raw_edges.append(
                    PreviewEdge(source=str(_read(edge, 'source')), target=str(_read(edge, 'target')))
                )

        total_nodes = len(nodes)
        kept = cls._keep_largest(nodes)
        kept_ids = {node.id for node in kept}
        return cls(nodes=kept, edges=cls._clean_edges(raw_edges, kept_ids), total_nodes=total_nodes)

    @staticmethod
    def _keep_largest(nodes: list[PreviewNode]) -> list[PreviewNode]:
        """Keep the biggest tables when over the cap, in their original order."""
        if len(nodes) <= MAX_PREVIEW_NODES:
            return nodes
        ranked = sorted(range(len(nodes)), key=lambda i: nodes[i].size, reverse=True)
        keep = set(ranked[:MAX_PREVIEW_NODES])
        return [node for i, node in enumerate(nodes) if i in keep]

    @staticmethod
    def _clean_edges(edges: list[PreviewEdge], node_ids: set[str]) -> list[PreviewEdge]:
        """Drop self-loops, duplicates (in either direction) and dangling edges."""
        seen: set[frozenset[str]] = set()
        cleaned: list[PreviewEdge] = []
        for edge in edges:
            if edge.source == edge.target:
                continue
            if edge.source not in node_ids or edge.target not in node_ids:
                continue
            pair = frozenset((edge.source, edge.target))
            if pair in seen:
                continue
            seen.add(pair)
            cleaned.append(edge)
            if len(cleaned) == MAX_PREVIEW_EDGES:
                break
        return cleaned

    def to_dict(self) -> dict:
        """Plain dict for persistence and API responses."""
        return {
            'nodes': [
                {
                    'id': n.id,
                    'x': n.x,
                    'y': n.y,
                    'submodel': n.submodel,
                    'cols': n.cols,
                    'nested_rows': n.nested_rows,
                }
                for n in self.nodes
            ],
            'edges': [{'source': e.source, 'target': e.target} for e in self.edges],
            'total_nodes': self.total_nodes,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> 'SolutionPreview | None':
        """Rebuild a stored preview; anything malformed becomes ``None``."""
        if not isinstance(raw, Mapping):
            return None
        try:
            nodes = [
                PreviewNode(
                    id=str(n['id']),
                    x=float(n['x']),
                    y=float(n['y']),
                    submodel=int(n['submodel']),
                    cols=int(n['cols']),
                    nested_rows=int(n['nested_rows']),
                )
                for n in raw['nodes']
            ]
            edges = [PreviewEdge(source=str(e['source']), target=str(e['target'])) for e in raw['edges']]
            total_nodes = int(raw['total_nodes'])
        except (KeyError, TypeError, ValueError):
            return None
        return cls(nodes=nodes, edges=edges, total_nodes=total_nodes)
