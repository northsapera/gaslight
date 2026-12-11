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
from typing import TypedDict, cast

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


def layout_staircase_graph(
    graph: GraphSnapshot, gap=1
) -> dict[str, tuple[float, float]]:
    """nodes: список имен нодов ['A', 'B', ...]

    edges: список кортежей (предок, потомок) или (предок, потомок, вес)
    default_weight: смещение по умолчанию, если вес не указан в ребре
    gap: отступ между хвостом одной лесенки и началом следующей
    """
    nodes = graph.nodes
    edges = graph.edges
    nodes_prop = graph.properties["nodes"]
    edges_prop = graph.properties["edges"]

    adj = defaultdict(list)
    parents = defaultdict(list)
    in_degree = {node: 0 for node in nodes}

    # 1. Собираем граф и считаем входящие ребра
    for edge in edges:
        u, v = edge
        w = edges_prop[edge]["weight"]

        adj[u].append((v, w))
        parents[v].append((u, w))
        in_degree[v] = in_degree.get(v, 0) + 1

    # Находим все точки входа (ноды без входящих ребер)
    roots = [n for n in nodes if in_degree[n] == 0]

    # Для корректного расчета при наличии общих потомков у разных лесенок
    # сначала выполним полную топологическую сортировку всего графа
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
    current_base_x = 0  # Стартовый X для текущей лесенки

    for root in roots:
        # Находим все ноды, достижимые из текущего root (его "лесенку")
        reachable = set()
        q = deque([root])
        while q:
            curr = q.popleft()
            if curr not in reachable:
                reachable.add(curr)
                for nxt, _ in adj[curr]:
                    q.append(nxt)

        # Задаем старт для текущей точки входа
        y_counter = itertools.count()
        coords[root] = (current_base_x, next(y_counter))
        rlen = len(cast(str, nodes_prop[root]["seq"]))
        max_x_in_staircase = current_base_x + rlen

        # Проходим по достижимым нодам в строгом топологическом порядке
        # (это гарантирует, что все предки нода уже имеют координаты)
        for node in topo_order:
            if node not in reachable or node == root:
                continue

            y = next(y_counter)
            nlen = len(cast(str, nodes_prop[node]["seq"]))

            # Если нод уже был вычислен в предыдущей лесенке (общий потомок),
            # решаем, обновлять ли его или оставить. Здесь мы проверяем всех доступных предков.
            valid_parents = [(p, w) for p, w in parents[node] if p in coords]

            if valid_parents:
                # Выбираем предка с самым большим weight ребра
                # (если веса равны, берется тот, у которого больше X)
                best_parent, best_weight = max(
                    valid_parents, key=lambda item: (item[1], coords[item[0]][0])
                )
                plen = len(cast(str, nodes_prop[best_parent]["seq"]))
                new_x = coords[best_parent][0] + plen - best_weight

                # Если нод уже посещался другой лесенкой, сдвигаем его только вправо
                if node in coords:
                    if coords[node][0] < new_x:
                        coords[node] = (new_x, y)
                else:
                    coords[node] = (new_x, y)

                max_x_in_staircase = max(max_x_in_staircase, coords[node][0] + nlen)

        # Следующая лесенка начнется правее самой дальней точки текущей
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

    # region positions old

    """# ── 2. X-координаты через двунаправленный BFS ─────────────────────
    #   new_node кладём в 0, вправо идём по out_edges, влево — по in_edges.
    x: dict[str, float] = {new_node: 0.0}

    queue: deque[str] = deque([new_node])
    while queue:
        u = queue.popleft()
        ux, ulen = x[u], read_lengths[u]
        for v, ov in out_edges[u]:
            if v in x:
                continue
            vlen = read_lengths[v]
            x[v] = ux + ulen - ov if 0 < ov < min(ulen, vlen) else ux + ulen
            queue.append(v)

    queue = deque([new_node])
    while queue:
        v = queue.popleft()
        vx, vlen = x[v], read_lengths[v]
        for u, ov in in_edges[v]:
            if u in x:
                continue
            ulen = read_lengths[u]
            x[u] = vx - ulen + ov if 0 < ov < min(ulen, vlen) else vx - ulen
            queue.append(u)

    # Несвязанные — за правой границей, чтобы не наложиться на корень.
    right = max((x[n] + read_lengths[n] for n in x), default=0.0)
    for n in nodes:
        if n not in x:
            x[n] = right
            right += read_lengths[n]

    # ── 3. Раскладка по лентам (greedy interval scheduling) ───────────
    #   Сортируем по x: результат не зависит от порядка узлов в графе.
    lanes: list[list[tuple[float, float]]] = []

    def lane_index(x0: float, x1: float) -> int:
        for i, busy in enumerate(lanes):
            if all(x1 <= s or x0 >= e for s, e in busy):
                busy.append((x0, x1))
                return i
        lanes.append([(x0, x1)])
        return len(lanes) - 1

    positions: dict[str, tuple[float, float]] = {}
    for n in sorted(nodes, key=lambda k: x[k]):
        x0 = x[n]
        positions[n] = (x0, float(lane_index(x0, x0 + read_lengths[n])))"""

    # endregion positions old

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
