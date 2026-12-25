"""Twin relationship/graph service (SIM-35).

Stores parent/child hierarchy and typed connections between components.
Supports queries such as children of a turbine, sensors measuring a bearing,
upstream/downstream dams, components affected by a fault, and all assets
contributing to a farm/site KPI.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class GraphNode:
    """A node in the twin relationship graph."""

    node_id: str
    node_type: str
    label: str | None = None
    properties: dict[str, Any] = field(default_factory=dict)


@dataclass
class GraphEdge:
    """A typed relationship between two nodes."""

    source_id: str
    target_id: str
    relationship: str  # contains, drives, measures, flowsInto, connectedTo, etc.
    properties: dict[str, Any] = field(default_factory=dict)


class TwinGraph:
    """Relationship graph for digital twin assets.

    Stores typed connections between components and supports navigation
    queries such as children, upstream/downstream, sensors measuring a
    component, etc.
    """

    def __init__(self):
        self._nodes: dict[str, GraphNode] = {}
        self._edges: dict[str, list[GraphEdge]] = {}  # source_id -> [edges]
        self._reverse_edges: dict[str, list[GraphEdge]] = {}  # target_id -> [edges]

    def add_node(self, node: GraphNode) -> None:
        """Add a node to the graph."""
        self._nodes[node.node_id] = node

    def add_edge(self, edge: GraphEdge) -> None:
        """Add a typed relationship edge."""
        self._edges.setdefault(edge.source_id, []).append(edge)
        self._reverse_edges.setdefault(edge.target_id, []).append(edge)

    def get_node(self, node_id: str) -> GraphNode | None:
        """Get a node by ID."""
        return self._nodes.get(node_id)

    def get_children(self, node_id: str) -> list[GraphNode]:
        """Get child nodes connected via 'contains' relationship."""
        children: list[GraphNode] = []
        for edge in self._edges.get(node_id, []):
            if edge.relationship == "contains":
                child = self._nodes.get(edge.target_id)
                if child is not None:
                    children.append(child)
        return children

    def get_parents(self, node_id: str) -> list[GraphNode]:
        """Get parent nodes connected via 'contains' relationship."""
        parents: list[GraphNode] = []
        for edge in self._reverse_edges.get(node_id, []):
            if edge.relationship == "contains":
                parent = self._nodes.get(edge.source_id)
                if parent is not None:
                    parents.append(parent)
        return parents

    def get_relationships(
        self,
        node_id: str,
        relationship: str | None = None,
        direction: str = "outgoing",  # outgoing, incoming, both
    ) -> list[GraphEdge]:
        """Get relationship edges for a node."""
        edges: list[GraphEdge] = []

        if direction in ("outgoing", "both"):
            for edge in self._edges.get(node_id, []):
                if relationship is None or edge.relationship == relationship:
                    edges.append(edge)

        if direction in ("incoming", "both"):
            for edge in self._reverse_edges.get(node_id, []):
                if relationship is None or edge.relationship == relationship:
                    edges.append(edge)

        return edges

    def get_connected(
        self,
        node_id: str,
        relationship: str | None = None,
        direction: str = "both",
    ) -> list[GraphNode]:
        """Get connected nodes via relationship edges."""
        connected: list[GraphNode] = []
        seen: set[str] = set()

        for edge in self.get_relationships(node_id, relationship, direction):
            if direction in ("outgoing", "both") and edge.source_id == node_id:
                target_id = edge.target_id
            else:
                target_id = edge.source_id

            if target_id in seen:
                continue
            seen.add(target_id)

            node = self._nodes.get(target_id)
            if node is not None:
                connected.append(node)

        return connected

    def find_path(self, start_id: str, end_id: str) -> list[str] | None:
        """Find a path between two nodes using BFS."""
        if start_id == end_id:
            return [start_id]

        visited: set[str] = {start_id}
        queue: list[tuple[str, list[str]]] = [(start_id, [start_id])]

        while queue:
            current_id, path = queue.pop(0)

            for edge in self._edges.get(current_id, []):
                next_id = edge.target_id
                if next_id == end_id:
                    return path + [next_id]
                if next_id not in visited:
                    visited.add(next_id)
                    queue.append((next_id, path + [next_id]))

        return None

    def all_nodes(self) -> list[GraphNode]:
        """Return all nodes in the graph."""
        return list(self._nodes.values())

    def all_edges(self) -> list[GraphEdge]:
        """Return all edges in the graph."""
        edges: list[GraphEdge] = []
        for edge_list in self._edges.values():
            edges.extend(edge_list)
        return edges


__all__ = [
    "GraphNode",
    "GraphEdge",
    "TwinGraph",
]
