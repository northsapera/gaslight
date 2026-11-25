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

"""Эта утилита с помощью переданного снапшота и настроек визуала возвращает позиции нод на сцене."""

import random

import networkx as nx

from src.core.config import LayoutType, glayouts
from src.core.graphsnapshot import *

__all__ = ["layout_coords"]


def _scale_coord(coords, scale, center):
    new_coords = (
        ((coords[0] - center[0]) * scale) + center[0],
        ((coords[1] - center[1]) * scale) + center[1],
    )
    return new_coords


def _scale_coord(coords, scale, center):
    new_coords = (
        ((coords[0] - center[0]) * scale) + center[0],
        ((coords[1] - center[1]) * scale) + center[1],
    )
    return new_coords


def random_layout_with_scale(
    G: nx.DiGraph | nx.Graph, scale: float, center: tuple[float, float], *args, **kwargs
):
    scaled_layout = {
        node: (
            random.randint(round(-scale), round(scale)) + center[0],
            random.randint(round(-scale), round(scale)) + center[1],
        )
        for node in G.nodes
    }

    return scaled_layout


def kamada_kawai_inverted(
    G, center: tuple[float, float], weight="weight", *args, **kwargs
):
    H = nx.Graph() if not G.is_directed() else nx.DiGraph()
    H.add_nodes_from(G.nodes(data=True))

    for u, v, data in G.edges(data=True):
        orig_weight = data.get(weight, 1.0)

        inv_weight = 1.0 / (orig_weight + 1e-5)

        edge_data = data.copy()
        edge_data["__layout_weight__"] = inv_weight
        H.add_edge(u, v, **edge_data)

    return {
        node: _scale_coord(pos, 3.0, center)
        for node, pos in nx.kamada_kawai_layout(
            H, *args, weight="__layout_weight__", center=center, **kwargs
        ).items()
    }


layout_funcs = {
    "spring": nx.spring_layout,
    "circular": nx.circular_layout,
    "kamada_kawai": kamada_kawai_inverted,
    "kamada_kawai": lambda center, *args, **kwargs: {
        node: _scale_coord(pos, 3.0, center)
        for node, pos in nx.kamada_kawai_layout(*args, center=center, **kwargs).items()
    },
    "shell": nx.shell_layout,
    "spectral": nx.spectral_layout,
    "random": random_layout_with_scale,
}


def layout_coords(
    graph: GraphSnapshot,
    layout_type: LayoutType,
    node_attributes: set[str] | None = None,
    edge_attributes: set[str] | None = None,
    **settings,
) -> dict[str, tuple[float, float]]:
    """Получить координаты нодов для распределения на сцене.

    Args:
        graph (GraphSnapshot): Снимок графа.
        layout_type (LayoutType): Тип распределения.
        node_attributes (set[str] | None, optional): Атрибуты нодов, которые могут быть использованы для распределения. Defaults to None.
        edge_attributes (set[str] | None, optional): Атрибуты ребер, которые могут быть использованы для распределения. Defaults to None.
        settings (**): Дополнительные настройки распределения.

    Raises:
        ValueError: Если передан неизвестный тип распределения.

    Returns:
        dict[str, tuple[float, float]]: Словарь `имя нода: точка`.
    """

    if node_attributes is None:
        node_attributes = set()
    if edge_attributes is None:
        edge_attributes = set()

    if layout_type not in glayouts:
        raise ValueError(
            f"Incorrect layout type `{layout_type}` passed! Type must be in {glayouts}."
        )

    graph_skeleton = graph.create_graph(
        node_attributes=node_attributes, edge_attributes=edge_attributes
    )

    layout = layout_funcs[layout_type](G=graph_skeleton, **settings)

    pos: dict[str, tuple[float, float]] = {
        node: tuple(coords) for node, coords in layout.items()
    }

    return pos
