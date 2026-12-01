from dataclasses import dataclass, field

from domain.entities.VersionEntity import NestedNode, Submodel

# A thumbnail is ~300px wide: past ~100 tables each one is a couple of pixels,
# so more detail is invisible and only grows the list payload.
MAX_PREVIEW_NODES = 100
MAX_PREVIEW_EDGES = 150


@dataclass(frozen=True)
class PreviewNode:
    """Value object: the minimum needed to draw one table in a thumbnail.

    `submodel` is the index of the submodel the table belongs to (it picks the
    header color, as on the canvas); `cols` counts the table's own columns and
    `nested_rows` the rows added by its nested tables (one header per nested
    table plus its columns, recursively).
    """

    id: str
    x: int
    y: int
    cols: int
    nested_rows: int
    submodel: int = 0


@dataclass(frozen=True)
class PreviewEdge:
    """Value object: a relationship line between two preview nodes."""

    source: str
    target: str


@dataclass(frozen=True)
class SolutionPreview:
    """Value object: lightweight summary of a version used to draw a thumbnail.

    Built when a version is saved, so listing solutions never has to read full
    schemas. Holds no column names or types. `total_nodes` counts every table in
    the version, including those left out by the cap.
    """

    nodes: list[PreviewNode] = field(default_factory=list)
    edges: list[PreviewEdge] = field(default_factory=list)
    total_nodes: int = 0

    @classmethod
    def from_submodels(cls, submodels: list[Submodel]) -> 'SolutionPreview':
        """Flatten every submodel into a capped preview.

        When there are more than MAX_PREVIEW_NODES tables, the biggest ones are
        kept (they dominate the drawing). Edges are kept only between kept nodes,
        without self-loops or duplicates (a line drawn twice looks the same).
        """
        all_nodes: list[PreviewNode] = []
        all_edges: list[tuple[str, str]] = []

        for submodel_index, submodel in enumerate(submodels):
            for node in submodel.nodes:
                all_nodes.append(
                    PreviewNode(
                        id=node.id,
                        x=round(node.position.x),
                        y=round(node.position.y),
                        cols=len(node.cols),
                        nested_rows=_count_nested_rows(node.nested_nodes),
                        submodel=submodel_index,
                    )
                )
            all_edges.extend((edge.source, edge.target) for edge in submodel.edges)

        kept_nodes = all_nodes
        if len(all_nodes) > MAX_PREVIEW_NODES:
            # sorted() is stable: ties keep the original order.
            biggest = sorted(all_nodes, key=lambda n: n.cols + n.nested_rows, reverse=True)
            biggest_ids = {n.id for n in biggest[:MAX_PREVIEW_NODES]}
            kept_nodes = [n for n in all_nodes if n.id in biggest_ids]

        kept_ids = {n.id for n in kept_nodes}
        edges: list[PreviewEdge] = []
        seen_pairs: set[tuple[str, str]] = set()

        for source, target in all_edges:
            if len(edges) >= MAX_PREVIEW_EDGES:
                break
            if source == target or source not in kept_ids or target not in kept_ids:
                continue
            pair = (source, target) if source < target else (target, source)
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            edges.append(PreviewEdge(source=source, target=target))

        return cls(nodes=kept_nodes, edges=edges, total_nodes=len(all_nodes))


def _count_nested_rows(nested_nodes: list[NestedNode] | None) -> int:
    """Rows a table grows by because of its nested tables (header + columns, recursively)."""
    rows = 0
    stack: list[NestedNode] = list(nested_nodes or [])
    while stack:
        nested = stack.pop()
        rows += 1 + len(nested.cols)
        stack.extend(nested.nested_nodes or [])
    return rows
