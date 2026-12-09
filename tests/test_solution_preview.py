"""Unit tests for the SolutionPreview value object and its use in SolutionEntity."""
import pytest

from domain.entities.SolutionEntity import SolutionEntity
from domain.entities.SolutionPreview import (
    MAX_PREVIEW_EDGES,
    MAX_PREVIEW_NODES,
    PreviewEdge,
    SolutionPreview,
)
from domain.entities.VersionEntity import (
    Column,
    Edge,
    NestedNode,
    Node,
    Position,
    Submodel,
    VersionEntity,
)


def col(i: int) -> Column:
    return Column(id=f"c{i}", name=f"secret_name_{i}", type="string")


def node(node_id: str, cols: int = 1, x: float = 0, y: float = 0, nested=None) -> Node:
    return Node(
        id=node_id,
        name=f"table_{node_id}",
        type="table",
        position=Position(x=x, y=y),
        cols=[col(i) for i in range(cols)],
        nested_nodes=nested,
    )


def raw_node(node_id: str, cols: int = 1) -> dict:
    """The shape Mongo returns: plain dicts inside a Submodel dataclass."""
    return {
        "id": node_id,
        "name": f"table_{node_id}",
        "type": "table",
        "position": {"x": 5, "y": 7},
        "cols": [{"id": f"c{i}", "name": "n", "type": "t"} for i in range(cols)],
        "nested_nodes": [],
    }


class TestFromSubmodels:
    def test_maps_nodes_with_position_submodel_and_row_counts(self):
        nested = [
            NestedNode(
                id="addr",
                name="address",
                cols=[col(1), col(2)],
                nested_nodes=[NestedNode(id="geo", name="geo", cols=[col(3)])],
            )
        ]
        submodels = [
            Submodel(nodes=[node("a", cols=2, x=10, y=20)]),
            Submodel(nodes=[node("b", cols=1, nested=nested)]),
        ]

        preview = SolutionPreview.from_submodels(submodels)

        first, second = preview.nodes
        assert (first.id, first.x, first.y, first.submodel, first.cols, first.nested_rows) == (
            "a", 10.0, 20.0, 0, 2, 0,
        )
        # address: header + 2 cols, geo: header + 1 col
        assert (second.submodel, second.cols, second.nested_rows) == (1, 1, 5)
        assert preview.total_nodes == 2

    def test_carries_no_column_names_or_types(self):
        preview = SolutionPreview.from_submodels([Submodel(nodes=[node("a", cols=3)])])

        assert "secret_name" not in str(preview.to_dict())

    def test_accepts_plain_dict_nodes_from_the_database(self):
        submodel = Submodel(
            nodes=[raw_node("a", cols=2), raw_node("b")],
            edges=[{"id": "e1", "source": "a", "target": "b"}],
        )

        preview = SolutionPreview.from_submodels([submodel])

        assert [(n.id, n.x, n.y, n.cols) for n in preview.nodes] == [("a", 5.0, 7.0, 2), ("b", 5.0, 7.0, 1)]
        assert preview.edges == [PreviewEdge(source="a", target="b")]

    def test_empty_version_gives_empty_preview(self):
        preview = SolutionPreview.from_submodels([])

        assert preview.to_dict() == {"nodes": [], "edges": [], "total_nodes": 0}


class TestEdges:
    def test_drops_self_loops_duplicates_and_dangling_edges(self):
        submodel = Submodel(
            nodes=[node("a"), node("b"), node("c")],
            edges=[
                Edge(id="1", source="a", target="b"),
                Edge(id="2", source="b", target="a"),  # same pair, reversed
                Edge(id="3", source="a", target="b"),  # exact duplicate
                Edge(id="4", source="c", target="c"),  # self-loop
                Edge(id="5", source="c", target="ghost"),  # unknown node
                Edge(id="6", source="b", target="c"),
            ],
        )

        preview = SolutionPreview.from_submodels([submodel])

        assert preview.edges == [PreviewEdge("a", "b"), PreviewEdge("b", "c")]

    def test_caps_edges(self):
        # 20 tables, every pair connected: 190 distinct edges, well under the node cap
        nodes = [node(str(i)) for i in range(20)]
        edges = [
            Edge(id=f"{a}-{b}", source=str(a), target=str(b))
            for a in range(20)
            for b in range(a + 1, 20)
        ]
        assert len(edges) > MAX_PREVIEW_EDGES

        preview = SolutionPreview.from_submodels([Submodel(nodes=nodes, edges=edges)])

        assert len(preview.edges) == MAX_PREVIEW_EDGES


class TestNodeCap:
    def test_keeps_largest_tables_in_original_order_and_reports_total(self):
        big_ids = {"big-1", "big-2"}
        nodes = [node(f"n{i}", cols=1) for i in range(MAX_PREVIEW_NODES)]
        nodes.insert(3, node("big-1", cols=50))
        nodes.append(node("big-2", cols=40))
        hub = Edge(id="e", source="big-1", target="big-2")

        preview = SolutionPreview.from_submodels([Submodel(nodes=nodes, edges=[hub])])

        kept_ids = [n.id for n in preview.nodes]
        assert len(kept_ids) == MAX_PREVIEW_NODES
        assert big_ids <= set(kept_ids)
        assert kept_ids.index("big-1") < kept_ids.index("big-2")
        assert preview.total_nodes == MAX_PREVIEW_NODES + 2
        assert preview.edges == [PreviewEdge("big-1", "big-2")]

    def test_edges_to_dropped_tables_are_removed(self):
        nodes = [node("big", cols=10)] + [node(f"n{i}") for i in range(MAX_PREVIEW_NODES)]
        dropped = nodes[-1].id
        edges = [Edge(id="e", source="big", target=dropped)]

        preview = SolutionPreview.from_submodels([Submodel(nodes=nodes, edges=edges)])

        assert dropped not in {n.id for n in preview.nodes}
        assert preview.edges == []


class TestSerialization:
    def test_round_trip(self):
        submodel = Submodel(nodes=[node("a", cols=2), node("b")], edges=[Edge(id="e", source="a", target="b")])
        preview = SolutionPreview.from_submodels([submodel])

        assert SolutionPreview.from_dict(preview.to_dict()) == preview

    @pytest.mark.parametrize(
        "raw",
        [
            None,
            "not a dict",
            {},
            {"nodes": [], "edges": []},  # no total_nodes
            {"nodes": [{"id": "a"}], "edges": [], "total_nodes": 1},  # node fields missing
            {"nodes": [], "edges": [{"source": "a"}], "total_nodes": 0},
            {"nodes": "oops", "edges": [], "total_nodes": 0},
        ],
    )
    def test_malformed_stored_preview_becomes_none(self, raw):
        assert SolutionPreview.from_dict(raw) is None


class TestSolutionEntity:
    def make_solution(self) -> SolutionEntity:
        return SolutionEntity(id="sol-1", name="Shop", user_id="user-1")

    def test_record_saved_version_sets_last_version_and_preview(self):
        solution = self.make_solution()
        version = VersionEntity(
            id="ver-1",
            submodels=[Submodel(nodes=[node("a", cols=3)])],
            description="project v1.0",
            solution_id="sol-1",
        )

        solution.record_saved_version(version)

        assert solution.last_version_saved == "ver-1"
        assert solution.preview == SolutionPreview.from_submodels(version.submodels)
        assert solution.last_updated_at is not None

    def test_record_saved_version_rejects_a_version_of_another_solution(self):
        solution = self.make_solution()
        foreign = VersionEntity(id="ver-9", submodels=[], description="x", solution_id="other")

        with pytest.raises(ValueError):
            solution.record_saved_version(foreign)

    def test_clear_saved_version(self):
        solution = self.make_solution()
        solution.record_saved_version(
            VersionEntity(id="ver-1", submodels=[], description="v", solution_id="sol-1")
        )

        solution.clear_saved_version()

        assert solution.last_version_saved == "unknown"
        assert solution.preview is None
