"""
Unit tests for SolutionPreview.from_submodels — the thumbnail summary that is
stored on a solution every time one of its versions is saved.
"""
from dataclasses import asdict

import pytest

from domain.entities.SolutionPreview import (
    MAX_PREVIEW_EDGES,
    MAX_PREVIEW_NODES,
    SolutionPreview,
)
from domain.entities.VersionEntity import (
    Column,
    Edge,
    NestedNode,
    Node,
    Position,
    Submodel,
)


def col(cid: str) -> Column:
    return Column(id=cid, name=cid, type="string")


def node(nid: str, x: float = 0, y: float = 0, cols: int = 1, nested_nodes: list[NestedNode] | None = None) -> Node:
    return Node(
        id=nid,
        name=nid,
        type="table",
        position=Position(x=x, y=y),
        cols=[col(f"{nid}-c{i}") for i in range(cols)],
        nested_nodes=nested_nodes,
    )


def nested(nid: str, cols: int = 1, children: list[NestedNode] | None = None) -> NestedNode:
    return NestedNode(
        id=nid,
        name=nid,
        cols=[col(f"{nid}-c{i}") for i in range(cols)],
        nested_nodes=children,
    )


def edge(source: str, target: str) -> Edge:
    return Edge(id=f"{source}->{target}", source=source, target=target)


def submodel(nodes: list[Node], edges: list[Edge] | None = None) -> Submodel:
    return Submodel(nodes=nodes, edges=edges or [])


@pytest.mark.unit
class TestSolutionPreviewNodes:

    def test_empty_version_gives_empty_preview(self):
        preview = SolutionPreview.from_submodels([])

        assert preview.nodes == []
        assert preview.edges == []
        assert preview.total_nodes == 0

    def test_keeps_position_rounded_and_column_count(self):
        preview = SolutionPreview.from_submodels([submodel([node("users", x=10.6, y=-3.4, cols=4)])])

        [users] = preview.nodes
        assert (users.id, users.x, users.y, users.cols, users.nested_rows) == ("users", 11, -3, 4, 0)

    def test_nested_rows_count_one_header_plus_columns_recursively(self):
        address = nested("address", cols=3, children=[nested("geo", cols=2)])
        preview = SolutionPreview.from_submodels([submodel([node("users", cols=2, nested_nodes=[address])])])

        # address: 1 header + 3 cols, geo: 1 header + 2 cols
        assert preview.nodes[0].nested_rows == 7

    def test_flattens_every_submodel(self):
        preview = SolutionPreview.from_submodels([
            submodel([node("a"), node("b")]),
            submodel([node("c")]),
        ])

        assert [n.id for n in preview.nodes] == ["a", "b", "c"]
        assert preview.total_nodes == 3

    def test_keeps_submodel_index_for_header_color(self):
        preview = SolutionPreview.from_submodels([
            submodel([node("a"), node("b")]),
            submodel([node("c")]),
        ])

        assert [(n.id, n.submodel) for n in preview.nodes] == [("a", 0), ("b", 0), ("c", 1)]

    def test_does_not_expose_column_names(self):
        preview = SolutionPreview.from_submodels([submodel([node("users", cols=2)])])

        assert "users-c0" not in repr(asdict(preview))

    def test_caps_nodes_keeping_the_biggest_and_reports_total(self):
        small = [node(f"small{i}", cols=1) for i in range(MAX_PREVIEW_NODES)]
        big = [node("big1", cols=9), node("big2", cols=8, nested_nodes=[nested("n", cols=5)])]

        preview = SolutionPreview.from_submodels([submodel(small + big)])

        ids = {n.id for n in preview.nodes}
        assert len(preview.nodes) == MAX_PREVIEW_NODES
        assert {"big1", "big2"} <= ids
        assert preview.total_nodes == MAX_PREVIEW_NODES + 2

    def test_cap_keeps_original_order(self):
        nodes = [node(f"n{i}", cols=1) for i in range(MAX_PREVIEW_NODES + 1)]
        nodes[50] = node("n50", cols=5)

        preview = SolutionPreview.from_submodels([submodel(nodes)])

        ids = [n.id for n in preview.nodes]
        assert ids == sorted(ids, key=lambda i: int(i[1:]))


@pytest.mark.unit
class TestSolutionPreviewEdges:

    def test_keeps_edges_between_nodes(self):
        preview = SolutionPreview.from_submodels([
            submodel([node("a"), node("b")], [edge("a", "b")]),
        ])

        assert [(e.source, e.target) for e in preview.edges] == [("a", "b")]

    def test_drops_self_loops_duplicates_and_reversed_duplicates(self):
        preview = SolutionPreview.from_submodels([
            submodel(
                [node("a"), node("b")],
                [edge("a", "a"), edge("a", "b"), edge("a", "b"), edge("b", "a")],
            ),
        ])

        assert [(e.source, e.target) for e in preview.edges] == [("a", "b")]

    def test_drops_edges_to_unknown_nodes(self):
        preview = SolutionPreview.from_submodels([
            submodel([node("a")], [edge("a", "ghost")]),
        ])

        assert preview.edges == []

    def test_drops_edges_to_nodes_left_out_by_the_cap(self):
        nodes = [node(f"n{i}", cols=2) for i in range(MAX_PREVIEW_NODES)] + [node("tiny", cols=0)]
        preview = SolutionPreview.from_submodels([submodel(nodes, [edge("n0", "tiny"), edge("n0", "n1")])])

        assert [(e.source, e.target) for e in preview.edges] == [("n0", "n1")]

    def test_caps_edges(self):
        nodes = [node(f"n{i}") for i in range(30)]
        edges = [edge(f"n{i}", f"n{j}") for i in range(30) for j in range(i + 1, 30)]

        preview = SolutionPreview.from_submodels([submodel(nodes, edges)])

        assert len(edges) > MAX_PREVIEW_EDGES
        assert len(preview.edges) == MAX_PREVIEW_EDGES
