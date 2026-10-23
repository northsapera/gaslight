#    Copyright 2026 Matvey Aleksandrovich Grigoryev

#    Licensed under the Apache License, Version 2.0 (the "License");
#    you may not use this file except in compliance with the License.
#    You may obtain a copy of the License at

#        http://www.apache.org/licenses/LICENSE-2.0

#    Unless required by applicable law or agreed to in writing, software
#    distributed under the License is distributed on an "AS IS" BASIS,
#    WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
#    See the License for the specific language governing permissions and
#    limitations under the License.

from __future__ import annotations

from collections.abc import Hashable
from dataclasses import dataclass
from typing import TypedDict

import networkx as nx

__all__ = ["GraphProperties", "GraphSnapshot"]


class GraphProperties(TypedDict):
    nodes: dict[str, dict[str, Hashable]]
    edges: dict[tuple[str, str], dict[str, Hashable]]


@dataclass(frozen=True)
class GraphSnapshot:
    """Неизменяемый снимок графа для передачи между потоками."""

    nodes: tuple[str, ...]
    edges: tuple[tuple[str, str], ...]
    nodes_properties: tuple[tuple[tuple[str, Hashable], ...], ...]
    edges_properties: tuple[tuple[tuple[str, Hashable], ...], ...]

    strict: bool = True

    def __post_init__(self) -> None:
        """Валидация запускается автоматически после инициализации полей датакласса."""
        for collection_name, properties_collection in [
            ("nodes_properties", self.nodes_properties),
            ("edges_properties", self.edges_properties),
        ]:
            for item_properties in properties_collection:
                for p in item_properties:
                    if not isinstance(p[0], str):
                        raise TypeError(
                            f"Property key '{p[0]}' in {collection_name} "
                            f"must be str, but got type {type(p[0]).__name__}."
                        )
                    if not isinstance(p[1], Hashable):
                        raise TypeError(
                            f"Property value '{p[1]}' (key: '{p[0]}') in {collection_name} "
                            f"must be Hashable, but got type {type(p[1]).__name__}."
                        )

        if self.strict:
            self._strict_validate()

    def _strict_validate(self):
        n_nodes = len(self.nodes)
        n_edges = len(self.edges)
        n_nodes_properties = len(self.nodes_properties)
        n_edges_properties = len(self.edges_properties)

        if n_nodes != n_nodes_properties or n_edges != n_edges_properties:
            raise ValueError(
                f"The number of nodes/edges and the number of records regarding their properties differ! "
                f"Number of `nodes: properties` : `{n_nodes}:{n_nodes_properties}` ; "
                f"number of `edges: properties` : `{n_edges}:{n_edges_properties}`"
            )

        for node in self.nodes:
            if not isinstance(node, str):
                raise TypeError(
                    f"Node name '{node}' must be str, but got type {type(node).__name__}."
                )

        for edge in self.edges:
            if not (
                isinstance(edge, tuple)
                and isinstance(edge[0], str)
                and isinstance(edge[1], str)
            ):
                raise TypeError(
                    f"Edge description '{edge}' must be tuple[str, str], but got type {type(edge).__name__}."
                )

    @property
    def properties(self) -> GraphProperties:
        """Восстанавливает словарь из неизменяемых структур."""
        n = dict(zip(self.nodes, (dict(p) for p in self.nodes_properties)))
        e = dict(zip(self.edges, (dict(p) for p in self.edges_properties)))
        return GraphProperties(nodes=n, edges=e)

    @classmethod
    def from_dict(cls, props: GraphProperties) -> GraphSnapshot:
        """Фабрика создания снимка из обычного словаря."""
        nodes = tuple(props["nodes"].keys())
        nodes_properties = tuple(
            tuple(node_props.items()) for node_props in props["nodes"].values()
        )

        edges = tuple(props["edges"].keys())
        edges_properties = tuple(
            tuple(edge_props.items()) for edge_props in props["edges"].values()
        )

        return cls(
            nodes=nodes,
            edges=edges,
            nodes_properties=nodes_properties,
            edges_properties=edges_properties,
            strict=True,
        )

    @classmethod
    def from_nx(
        cls,
        graph: nx.DiGraph | nx.Graph,
        extra: GraphProperties | None = None,
    ) -> GraphSnapshot:
        """Фабрика создания снимка из объекта NetworkX Graph или DiGraph.

        Args:
            graph (nx.DiGraph | nx.Graph): Граф для создания снимка.
            extra (GraphProperties | None, optional): Дополнительные аттрибуты. Будут добавлены в свойства.\
            При пересечении перезаписывают. Аттрибуты для объектов, которых нет в графе, игнорируются. Defaults to None.

        Returns:
            GraphSnapshot: Неизменяемый снимок графа.
        """

        nodes_data = list(graph.nodes(data=True))
        if nodes_data:
            raw_nodes, raw_dicts = zip(*nodes_data)
            raw_node_props = [dict(p) for p in raw_dicts]

            if extra is not None and extra.get("nodes"):
                node_to_idx = {node: i for i, node in enumerate(raw_nodes)}
                for n, values in extra["nodes"].items():
                    if n in node_to_idx:
                        raw_node_props[node_to_idx[n]].update(values)

            nodes = tuple(raw_nodes)
            nodes_properties = tuple(tuple(p.items()) for p in raw_node_props)
        else:
            nodes, nodes_properties = (), ()

        edges_data = list(graph.edges(data=True))
        if edges_data:
            raw_u, raw_v, raw_dicts = zip(*edges_data)
            raw_edges = tuple(zip(raw_u, raw_v))
            raw_edge_props = [dict(p) for p in raw_dicts]

            if extra is not None and extra.get("edges"):
                edge_to_idx = {edge: i for i, edge in enumerate(raw_edges)}
                for e, values in extra["edges"].items():
                    if e in edge_to_idx:
                        raw_edge_props[edge_to_idx[e]].update(values)

            edges = raw_edges
            edges_properties = tuple(tuple(p.items()) for p in raw_edge_props)
        else:
            edges, edges_properties = (), ()

        return cls(
            nodes=nodes,
            edges=edges,
            nodes_properties=nodes_properties,
            edges_properties=edges_properties,
            strict=True,
        )

    def create_graph(
        self,
        node_attributes: set[str] | None = None,
        edge_attributes: set[str] | None = None,
    ) -> nx.DiGraph:
        """Создает и возвращает объект NetworkX DiGraph из снимка, фильтруя нужные атрибуты для узлов и ребер."""

        if node_attributes is None:
            node_attributes = set()
        if edge_attributes is None:
            edge_attributes = set()

        graph = nx.DiGraph()

        for node, props in zip(self.nodes, self.nodes_properties):
            prop_dict = dict(props)
            filtered_props = {
                k: prop_dict[k] for k in (node_attributes & prop_dict.keys())
            }
            graph.add_node(node, **filtered_props)

        for (u, v), props in zip(self.edges, self.edges_properties):
            prop_dict = dict(props)
            filtered_props = {
                k: prop_dict[k] for k in (edge_attributes & prop_dict.keys())
            }
            graph.add_edge(u, v, **filtered_props)

        return graph
