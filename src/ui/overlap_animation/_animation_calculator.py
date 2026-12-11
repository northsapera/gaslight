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

import itertools
from collections import defaultdict, deque
from collections.abc import Hashable
from dataclasses import dataclass
from typing import Any, TypedDict, cast

from src.core.graphsnapshot import GraphProperties, GraphSnapshot

_LENGTH_KEYS = ("length", "len", "size")
_OVERLAP_KEYS = ("overlap", "overlap_len", "length", "weight")


@dataclass(frozen=True)
class Way:
    anchor: str
    way: tuple[float, ...]
    steps: tuple[str, ...]

    edge: tuple[str, str]

    @property
    def positions(self) -> dict[str, float]:
        return dict(zip(self.steps, self.way))


@dataclass(frozen=True)
class LinearReads:
    new_read: str
    ways: tuple[Way, ...]
    result_positions: dict[str, tuple[float, float]]


def _get_int(d: dict, keys: tuple[str, ...], default: int = 0) -> int:
    for k in keys:
        if k in d:
            try:
                return int(d[k])
            except (TypeError, ValueError):
                pass
    return default


def _find_cycle_edges(
    nodes: tuple[str, ...],
    adj: dict[str, list[str]],
) -> list[tuple[str, str]]:
    """Ищет первый попавшийся цикл в графе и возвращает список его ребер."""
    state = {node: 0 for node in nodes}  # 0: unvisited, 1: visiting, 2: visited
    path: list[str] = []
    cycle_edges: list[tuple[str, str]] = []

    def dfs(u: str) -> bool:
        state[u] = 1
        path.append(u)

        for v in adj[u]:
            if state[v] == 1:
                idx = path.index(v)
                cycle_nodes = path[idx:]
                for i in range(len(cycle_nodes)):
                    curr_u = cycle_nodes[i]
                    curr_v = cycle_nodes[(i + 1) % len(cycle_nodes)]
                    cycle_edges.append((curr_u, curr_v))
                return True
            if state[v] == 0 and dfs(v):
                return True

        path.pop()
        state[u] = 2
        return False

    for node in nodes:
        if state[node] == 0 and dfs(node):
            return cycle_edges

    return []


def _remove_cycles_by_min_weight(
    nodes: tuple[str, ...],
    edges: tuple[tuple[str, str], ...],
    edges_prop: dict[tuple[str, str], dict[str, Any]],
) -> list[tuple[str, str]]:
    """Находит циклы через DFS и удаляет из каждого ребро с минимальным весом."""
    active_edges = set(edges)

    while True:
        adj: dict[str, list[str]] = defaultdict(list)
        for u, v in active_edges:
            adj[u].append(v)

        cycle_edges = _find_cycle_edges(nodes, adj)
        if not cycle_edges:
            break

        # Удаляем из найденного цикла ребро с наименьшим весом
        weakest_edge = min(cycle_edges, key=lambda e: edges_prop[e]["weight"])
        active_edges.remove(weakest_edge)

    return list(active_edges)


def layout_staircase_graph(
    graph: GraphSnapshot, gap=1
) -> dict[str, tuple[float, float]]:
    nodes = graph.nodes
    nodes_prop = graph.properties["nodes"]
    edges_prop = graph.properties["edges"]

    # Очищаем ребра от циклов перед построением графа
    dag_edges = _remove_cycles_by_min_weight(nodes, graph.edges, edges_prop)

    adj = defaultdict(list)
    parents = defaultdict(list)
    in_degree = {node: 0 for node in nodes}

    # 1. Собираем ациклический граф и считаем входящие ребра
    for edge in dag_edges:
        u, v = edge
        w = edges_prop[edge]["weight"]

        adj[u].append((v, w))
        parents[v].append((u, w))
        in_degree[v] = in_degree.get(v, 0) + 1

    # Находим все точки входа (ноды без входящих ребер)
    roots = [n for n in nodes if in_degree[n] == 0]

    # Топологическая сортировка всего графа
    temp_in_degree = in_degree.copy()
    topo_queue = deque(roots)
    topo_order = []

    while topo_queue:
        u = topo_queue.popleft()
        topo_order.append(u)
        for v, _ in adj[u]:
            temp_in_degree[v] -= 1
            if temp_in_degree[v] == 0:
                topo_queue.append(v)

    # 2. Считаем координаты X лесенка за лесенкой
    coords: dict[str, tuple[float, float]] = {}
    current_base_x = 0

    for root in roots:
        reachable = set()
        q = deque([root])
        while q:
            curr = q.popleft()
            if curr not in reachable:
                reachable.add(curr)
                for nxt, _ in adj[curr]:
                    q.append(nxt)

        y_counter = itertools.count()
        coords[root] = (current_base_x, next(y_counter))
        rlen = len(cast(str, nodes_prop[root]["seq"]))
        max_x_in_staircase = current_base_x + rlen

        for node in topo_order:
            if node not in reachable or node == root:
                continue

            y = next(y_counter)
            nlen = len(cast(str, nodes_prop[node]["seq"]))

            valid_parents = [(p, w) for p, w in parents[node] if p in coords]

            if valid_parents:
                best_parent, best_weight = max(
                    valid_parents, key=lambda item: (item[1], coords[item[0]][0])
                )
                plen = len(cast(str, nodes_prop[best_parent]["seq"]))
                new_x = coords[best_parent][0] + plen - best_weight

                if node in coords:
                    if coords[node][0] < new_x:
                        coords[node] = (new_x, y)
                else:
                    coords[node] = (new_x, y)

                max_x_in_staircase = max(max_x_in_staircase, coords[node][0] + nlen)

        current_base_x = max_x_in_staircase + gap

    # 3. Убираем пустые разрывы по оси X (компакция слева направо)
    if not coords:
        return coords

    # Собираем интервалы [start_x, end_x] для каждого нода
    intervals = []
    for node, (x, _) in coords.items():
        nlen = len(cast(str, nodes_prop[node]["seq"]))
        intervals.append((x, x + nlen))

    # Сортируем интервалы по начальной координате X
    intervals.sort(key=lambda item: item[0])

    # Объединяем пересекающиеся интервалы, чтобы найти "острова" занятого пространства
    merged = [intervals[0]]
    for current_start, current_end in intervals[1:]:
        prev_start, prev_end = merged[-1]
        # Если интервалы пересекаются или расстояние между ними <= gap
        if current_start <= prev_end + gap:
            merged[-1] = (prev_start, max(prev_end, current_end))
        else:
            merged.append((current_start, current_end))

    # Считаем, насколько нужно сдвинуть каждый "остров" влево
    # Формат: (исходный_start_x_острова, величина_сдвига_влево)
    shifts = []
    accumulated_shift = 0

    # Первый остров прижимаем к 0 (если нужно)
    if merged[0][0] > 0:
        accumulated_shift = merged[0][0]
    shifts.append((merged[0][0], accumulated_shift))

    for i in range(1, len(merged)):
        prev_end = merged[i - 1][1]
        curr_start = merged[i][0]
        # Вычисляем лишнюю пустоту сверх положенного gap
        empty_space = curr_start - prev_end - gap
        if empty_space > 0:
            accumulated_shift += empty_space
        shifts.append((curr_start, accumulated_shift))

    # Применяем вычисленные сдвиги к координатам нодов
    compacted_coords: dict[str, tuple[float, float]] = {}
    for node, (x, y) in coords.items():
        # Находим, к какому "острову" относится нод
        shift = 0
        for island_start, island_shift in reversed(shifts):
            if x >= island_start:
                shift = island_shift
                break
        compacted_coords[node] = (x - shift, y)

    return compacted_coords


def calculate_init_ways_and_positions(
    graph: GraphSnapshot, new_node: str
) -> LinearReads:
    """Карта позиций ридов (x — основания, y — лента сетки) и маршруты
    проскальзывания new_node относительно прямых соседей.

    Направление рёбер трактуется как «порядок вдоль последовательности»:
    ребро u→v с оверлапом ov означает, что v начинается в
    ``x[u] + len(u) - ov`` (u левее v).
    """
    props = graph.properties

    nodes = list(graph.nodes)

    if new_node not in nodes:
        raise ValueError(f"Node {new_node!r} not found in graph")

    read_lengths = {n: _get_int(props["nodes"].get(n, {}), _LENGTH_KEYS) for n in nodes}

    # ── 1. Разделяем рёбра по направлению ─────────────────────────────
    out_edges: dict[str, list[tuple[str, int]]] = {n: [] for n in nodes}
    in_edges: dict[str, list[tuple[str, int]]] = {n: [] for n in nodes}
    for u, v in graph.edges:
        ov = _get_int(props["edges"].get((u, v), {}), _OVERLAP_KEYS)
        out_edges[u].append((v, ov))
        in_edges[v].append((u, ov))

    positions = layout_staircase_graph(graph=graph)

    ways: list[Way] = []
    nlen = read_lengths[new_node]

    for u, ov in in_edges[new_node]:
        ulen = read_lengths[u]

        start_x = ulen - nlen
        end_x = ulen
        overlap_x = ulen - ov if 0 < ov <= min(nlen, ulen) else None

        if overlap_x is not None:
            ways.append(
                Way(
                    anchor=u,
                    way=(start_x, overlap_x),
                    steps=("start", "overlap"),
                    edge=(u, new_node),
                )
            )
        else:
            ways.append(
                Way(
                    anchor=u,
                    way=(start_x, end_x),
                    steps=("start", "end"),
                    edge=(u, new_node),
                )
            )

    for v, ov in out_edges[new_node]:
        vlen = read_lengths[v]

        start_x = 0
        end_x = -nlen
        overlap_x = -nlen + ov if 0 < ov <= min(vlen, nlen) else None

        if overlap_x is not None:
            ways.append(
                Way(
                    anchor=v,
                    way=(start_x, overlap_x),
                    steps=("start", "overlap"),
                    edge=(new_node, v),
                )
            )
        else:
            ways.append(
                Way(
                    anchor=v,
                    way=(start_x, end_x),
                    steps=("start", "end"),
                    edge=(new_node, v),
                )
            )

    return LinearReads(
        new_read=new_node,
        ways=tuple(ways),
        result_positions=positions,
    )
