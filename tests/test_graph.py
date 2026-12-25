"""Tests for SIM-35: Twin relationship/graph service."""

from digital_twin.twin.graph import GraphNode, GraphEdge, TwinGraph


def test_graph_nodes_and_edges():
    graph = TwinGraph()

    # Add nodes
    turbine = GraphNode(node_id="t1", node_type="turbine", label="Turbine 1")
    gearbox = GraphNode(node_id="g1", node_type="gearbox", label="Gearbox 1")
    generator = GraphNode(node_id="gen1", node_type="generator", label="Generator 1")
    graph.add_node(turbine)
    graph.add_node(gearbox)
    graph.add_node(generator)

    # Add edges
    graph.add_edge(GraphEdge("t1", "g1", "drives"))
    graph.add_edge(GraphEdge("g1", "gen1", "drives"))

    assert graph.get_node("t1") is not None
    assert graph.get_node("t1").node_type == "turbine"
    assert graph.get_node("nonexistent") is None


def test_graph_children_and_parents():
    graph = TwinGraph()
    graph.add_node(GraphNode("farm", "farm", "Wind Farm"))
    graph.add_node(GraphNode("t1", "turbine", "Turbine 1"))
    graph.add_node(GraphNode("t2", "turbine", "Turbine 2"))
    graph.add_edge(GraphEdge("farm", "t1", "contains"))
    graph.add_edge(GraphEdge("farm", "t2", "contains"))

    children = graph.get_children("farm")
    assert len(children) == 2
    child_ids = {c.node_id for c in children}
    assert child_ids == {"t1", "t2"}

    parents = graph.get_parents("t1")
    assert len(parents) == 1
    assert parents[0].node_id == "farm"


def test_graph_relationships():
    graph = TwinGraph()
    graph.add_node(GraphNode("t1", "turbine", "Turbine 1"))
    graph.add_node(GraphNode("g1", "gearbox", "Gearbox 1"))
    graph.add_edge(GraphEdge("t1", "g1", "drives"))
    graph.add_edge(GraphEdge("g1", "t1", "connectedTo"))

    # Outgoing drives from t1
    edges = graph.get_relationships("t1", "drives", "outgoing")
    assert len(edges) == 1
    assert edges[0].target_id == "g1"

    # Incoming drives to g1
    edges = graph.get_relationships("g1", "drives", "incoming")
    assert len(edges) == 1
    assert edges[0].source_id == "t1"


def test_graph_connected():
    graph = TwinGraph()
    graph.add_node(GraphNode("farm", "farm", "Farm"))
    graph.add_node(GraphNode("t1", "turbine", "Turbine 1"))
    graph.add_node(GraphNode("g1", "gearbox", "Gearbox 1"))
    graph.add_edge(GraphEdge("farm", "t1", "contains"))
    graph.add_edge(GraphEdge("t1", "g1", "drives"))

    # Outgoing from farm
    connected = graph.get_connected("farm")
    assert len(connected) == 1
    assert connected[0].node_id == "t1"

    # Both directions from t1
    connected = graph.get_connected("t1", direction="both")
    assert len(connected) == 2
    ids = {n.node_id for n in connected}
    assert ids == {"farm", "g1"}


def test_graph_find_path():
    graph = TwinGraph()
    graph.add_node(GraphNode("a", "a", "A"))
    graph.add_node(GraphNode("b", "b", "B"))
    graph.add_node(GraphNode("c", "c", "C"))
    graph.add_edge(GraphEdge("a", "b", "contains"))
    graph.add_edge(GraphEdge("b", "c", "contains"))

    path = graph.find_path("a", "c")
    assert path == ["a", "b", "c"]

    # No path
    path = graph.find_path("c", "a")
    assert path is None


def test_graph_all_nodes_and_edges():
    graph = TwinGraph()
    graph.add_node(GraphNode("n1", "type1", "Node 1"))
    graph.add_node(GraphNode("n2", "type2", "Node 2"))
    graph.add_edge(GraphEdge("n1", "n2", "contains"))

    assert len(graph.all_nodes()) == 2
    assert len(graph.all_edges()) == 1


__all__ = []
