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

"""Движок геномного сборщика. Работает по упрощенному принципу жадного оверлапа."""

import heapq
from collections import deque
from collections.abc import Generator, Hashable
from dataclasses import dataclass, field

import networkx as nx

from src.assembler.engine.engine_config import AssemblerResponseTypes
from src.core.config import Sequence
from src.core.graphsnapshot import GraphSnapshot
from src.core.threadsafeconter import ThreadSafeCounter

__all__ = ["AssemblerConfig", "AssemblerResponse", "GenomeAssemblyEngine"]


@dataclass
class AssemblerConfig:
    reads: list[Sequence]
    min_overlap: int = 10
    chunk_k: int = 3
    min_chunks: int = 1
    clean: bool = True
    max_tip_length: int = 100
    in_out_degrees: int = 1


@dataclass
class AssemblerResponse:
    step: int
    action: AssemblerResponseTypes
    graph: GraphSnapshot
    active_contig: dict[str, str]
    next_step_is_another_block: bool = False
    extra: dict[str, Hashable] = field(default_factory=dict)


class GenomeAssemblyEngine:
    """
    Геномный сборщик, работающий по упрощенному алгоритму жадного оверлапа.

    Инициализирует граф перекрытий (пошагово), при `clean = True` очищает граф от транзитивных ребер, тупиков и пузырей.
    сливает ноды (пошагово) для получения контигов.

    Работает пошагово. Возвращает свое состояние через итератор в виде `AssemblerResponse`.
    """

    def __init__(self, config: AssemblerConfig):
        self.config = config

        self.reads = self.config.reads
        self.reads_amount = len(self.reads)

        self.chunk_k = self.config.chunk_k
        self.reads_chunklib = {
            read.name: self._get_chunklib(read) for read in self.reads
        }

        self.min_overlap = self.config.min_overlap
        self.min_chunks = self.config.min_chunks

        self.max_tip_length = self.config.max_tip_length
        self.in_out_degrees = self.config.in_out_degrees

        self.graph = nx.DiGraph()

        self.step_count = ThreadSafeCounter()

        self.clean = self.config.clean

        self.session = self.run_assembly()

        self.result = None

    def _get_chunklib(self, read: Sequence) -> set[str]:
        """Получение множества чанков рида. Режет с начала и с конца.

        Args:
            read (str): Рид.

        Returns:
            set[str]: Чанки.
        """
        # Чанки с префикса
        pref_chunks = [
            read.seq[i : i + self.chunk_k]
            for i in range(0, len(read.seq), self.chunk_k)
            if len(read.seq[i : i + self.chunk_k]) == self.chunk_k
        ]

        # Чанки с суффика
        rev_read = read.seq[::-1]
        reverse_chunks = [
            rev_read[i : i + self.chunk_k]
            for i in range(0, len(rev_read), self.chunk_k)
        ]
        suf_chunks = [
            chunk[::-1] for chunk in reverse_chunks if len(chunk) == self.chunk_k
        ]

        # Объединяем в set
        return set(pref_chunks + suf_chunks)

    def _find_overlap(
        self,
        seq1: str,
        seq2: str,
        seq1_chunklib: set[str],
        seq2_chunklib: set[str],
        error_rate: float = 0.05,
        min_chunk_overlap: int = 3,
    ) -> int:
        """Поиск максимального перекрытия суффикса seq1 и префикса seq2 с допуском ошибок секвенирования.
        Предварительно проверяет пересечения по чанкам.

        Args:
            seq1 (str): Сиквенс 1.
            seq2 (str): Сиквенс 1.
            seq1_chunklib (set[str]): Чанки сиквенса 1.
            seq2_chunklib (set[str]): Чанки сиквенса 2.
            error_rate (float, optional): Допустимое количество ошибок. Процент (доля единицы) от длины сиквенса. Defaults to 0.05.
            min_chunk_overlap (int, optional): Минимальное количество совпадающих чанков. Defaults to 3.

        Returns:
            int: Длина перекрытия. Если перекрытие не найдено или не хватает совпадений чанков, возвращает 0.
        """

        chunk_overlap = seq1_chunklib & seq2_chunklib
        if len(chunk_overlap) < min_chunk_overlap:
            return 0

        for l in range(min(len(seq1), len(seq2)), self.min_overlap - 1, -1):
            suffix = seq1[-l:]
            prefix = seq2[:l]

            # Считаем количество несовпадений на одинаковой длине (l)
            mismatches = sum(c1 != c2 for c1, c2 in zip(suffix, prefix))

            # Задаем допустимый порог ошибок
            max_allowed_errors = int(l * error_rate)

            if mismatches <= max_allowed_errors:
                return l

        return 0

    def _remove_tips(
        self, graph: nx.DiGraph, max_tip_length: int, in_out_degrees: int
    ) -> bool:
        """Удаление тупиков. Ищет кандидатные тупики и трассирует путь до ближайшего разветвления / обрыва / превышения порога длины.
        Удаляет всю цепочку нодов, если ее длина (с учетом перекрытий) меньше порога. Продролжает чистить до момента,
        пока тупиков не останется.

        Args:
            graph (nx.DiGraph): Граф для чистки.
            max_tip_length (int): Максимальная длина цепочки, считающейся тупиком.
            in_out_degrees (int): Максимальное количество входящих / исходящих соседей у нода, с которого начинается трассировка.
        """

        removed = True
        was_active = False

        while removed:
            removed = False
            nodes_to_remove = set()

            for node in list(graph.nodes()):
                if node in nodes_to_remove:
                    continue

                in_deg = graph.in_degree(node)
                out_deg = graph.out_degree(node)

                # Кандидатные тупики: стоки (нет исходящих) или истоки (нет входящих)
                is_sink_tip = out_deg == 0 and in_deg <= in_out_degrees
                is_source_tip = in_deg == 0 and out_deg <= in_out_degrees

                if not (is_sink_tip or is_source_tip):
                    continue

                # Двусторонняя очередь для хранения пути в порядке от начала к концу
                path_deque = deque([node])
                total_length = len(graph.nodes[node]["seq"])
                current = node
                is_valid_tip = True

                if is_sink_tip:
                    # Двигаемся назад по предкам (в сторону начала тупика)
                    while True:
                        preds = list(graph.predecessors(current))
                        if len(preds) != 1:
                            break
                        pred = preds[0]
                        # Если у предка есть другие исходящие пути — это точка разветвления
                        if graph.out_degree(pred) != 1:
                            break

                        # Считаем длину с учетом оверлапа на лету
                        weight = (
                            graph[pred][current].get("weight", 0)
                            if graph.has_edge(pred, current)
                            else 0
                        )
                        pred_seq_len = len(graph.nodes[pred]["seq"])
                        new_length = total_length + pred_seq_len - weight

                        # Ранний выход, если ветка длиннее лимита (это не тупик)
                        if new_length > max_tip_length:
                            is_valid_tip = False
                            break

                        total_length = new_length
                        path_deque.appendleft(pred)
                        current = pred

                else:
                    # Двигаемся вперед по потомкам (в сторону конца тупика)
                    while True:
                        succs = list(graph.successors(current))
                        if len(succs) != 1:
                            break
                        succ = succs[0]
                        # Если в потомка вливаются другие пути — это точка слияния/разветвления
                        if graph.in_degree(succ) != 1:
                            break

                        # Считаем длину с учетом оверлапа на лету
                        weight = (
                            graph[current][succ].get("weight", 0)
                            if graph.has_edge(current, succ)
                            else 0
                        )
                        succ_seq_len = len(graph.nodes[succ]["seq"])
                        new_length = total_length + succ_seq_len - weight

                        # Ранний выход, если ветка длиннее лимита
                        if new_length > max_tip_length:
                            is_valid_tip = False
                            break

                        total_length = new_length
                        path_deque.append(succ)
                        current = succ

                # Если ветка подтверждена как короткий тупик, помечаем все ее узлы на удаление
                if is_valid_tip and total_length <= max_tip_length:
                    for n in path_deque:
                        nodes_to_remove.add(n)

            if nodes_to_remove:
                graph.remove_nodes_from(nodes_to_remove)
                removed = True
                was_active = True

        return was_active

    def _remove_bubbles(self, graph: nx.DiGraph) -> bool:
        """Ищет и схлопывает простые пузыри (структура 'ромб': A -> B1 -> C и A -> B2 -> C)."""

        was_active = False

        nodes_to_remove = set()

        for u in list(graph.nodes()):
            if u in nodes_to_remove:
                continue

            # Получаем всех потомков узла u
            successors = list(graph.successors(u))
            if len(successors) < 2:
                continue

            # Проверяем пары потомков на наличие общего последующего узла (C)
            for i in range(len(successors)):
                for j in range(i + 1, len(successors)):
                    b1, b2 = successors[i], successors[j]

                    b1_succ = set(graph.successors(b1))
                    b2_succ = set(graph.successors(b2))
                    common_succ = b1_succ.intersection(b2_succ)

                    if common_succ:
                        # Нашли пузырь между u и общими потомками (например, через b1 и b2)
                        # Выбираем лучший узел (например, у которого длиннее последовательность или больше вес)
                        len1 = graph.nodes[b1].get("length", 0)
                        len2 = graph.nodes[b2].get("length", 0)

                        # Оставляем тот, что длиннее (или надежнее), второй удаляем
                        if len1 >= len2:
                            nodes_to_remove.add(b2)
                        else:
                            nodes_to_remove.add(b1)

        # Удаляем проигравшие в пузырях узлы
        if nodes_to_remove:
            graph.remove_nodes_from(nodes_to_remove)
            was_active = True

        return was_active

    def _remove_transitive_edges(self, graph: nx.DiGraph) -> bool:
        """Ищет и схлопывает простые транзитивные ребра (структура с промежуточым узлом: A -> B -> C и A -> C)."""

        was_active = False

        edges_to_remove = set()

        for u in list(graph.nodes()):
            # Находим всех прямых потомков u (пути длиной 1 шаг)
            direct_successors = set(graph.successors(u))
            if not direct_successors:
                continue

            # Для каждого промежуточного узла w проверяем его потомков (пути длиной 2 шага: u -> w -> v)
            for w in direct_successors:
                for v in graph.successors(w):
                    if v == u:
                        continue  # Избегаем петли на себя

                    # Если у нас одновременно есть и путь u -> w -> v, и прямое ребро u -> v
                    if v in direct_successors:
                        # Сравниваем веса (длины перекрытий), чтобы удалять только то ребро, которое легче
                        weight_direct = graph[u][v].get("weight", 0)
                        weight_path = min(
                            graph[u][w].get("weight", 0), graph[w][v].get("weight", 0)
                        )

                        # Если прямое ребро не длиннее обходного пути, оно точно избыточно
                        if weight_direct <= weight_path:
                            edges_to_remove.add((u, v))

        if edges_to_remove:
            graph.remove_edges_from(edges_to_remove)
            was_active = True

        return was_active

    def _get_active_contings(self):
        return {n: d["seq"] for n, d in self.graph.nodes(data=True)}

    def initialize_graph_generator(self) -> Generator[AssemblerResponse]:
        """Генератор для поэтапного добавления нод и поиска ребер."""

        for i, read_i in enumerate(self.reads):
            # 1. Добавляем текущую ноду в граф
            self.graph.add_node(
                read_i.name,
                seq=read_i.seq,
                quality=read_i.quality,
                length=len(read_i.seq),
                merges=0,
                status="read",
            )

            # 2. Ищем оверлапы со всеми ранее добавленными нодами (от 0 до i-1)
            for j in range(i):
                read_j = self.reads[j]

                # Проверяем оверлап: от i к j
                overlap_ij = self._find_overlap(
                    read_i.seq,
                    read_j.seq,
                    self.reads_chunklib[read_i.name],
                    self.reads_chunklib[read_j.name],
                    min_chunk_overlap=self.min_chunks,
                )
                if overlap_ij >= self.min_overlap:
                    self.graph.add_edge(
                        read_i.name,
                        read_j.name,
                        weight=overlap_ij,
                        status="standartedge",
                    )

                # Проверяем оверлап: от j к i
                overlap_ji = self._find_overlap(
                    read_j.seq,
                    read_i.seq,
                    self.reads_chunklib[read_j.name],
                    self.reads_chunklib[read_i.name],
                    min_chunk_overlap=self.min_chunks,
                )
                if overlap_ji >= self.min_overlap:
                    self.graph.add_edge(
                        read_j.name,
                        read_i.name,
                        weight=overlap_ji,
                        status="standartedge",
                    )

            # Проверяем, что это последний нод
            added_reads = i + 1
            next_step_is_another_block = False
            if added_reads == self.reads_amount:
                next_step_is_another_block = True

            # 3. Возвращаем текущее состояние графа на этом шаге
            yield AssemblerResponse(
                step=self.step_count(),
                action="new_node",
                graph=GraphSnapshot.from_nx(self.graph),
                active_contig=self._get_active_contings(),
                next_step_is_another_block=next_step_is_another_block,
                extra={
                    "left": self.reads_amount - added_reads,
                    "new_node": read_i.name,
                },
            )

    def trim_graph_generator(self) -> Generator[AssemblerResponse]:
        """Очистка графа 'до победного'."""

        trimming = True
        while trimming:
            # Убираем транзитивные ребра
            transitives_was_removed = self._remove_transitive_edges(self.graph)
            yield AssemblerResponse(
                step=self.step_count(),
                action="trim",
                graph=GraphSnapshot.from_nx(self.graph),
                active_contig=self._get_active_contings(),
                extra={"trim_type": "trasitive_edges"},
            )

            # Убираем тупики
            tips_was_removed = self._remove_tips(
                self.graph,
                max_tip_length=self.max_tip_length,
                in_out_degrees=self.in_out_degrees,
            )
            yield AssemblerResponse(
                step=self.step_count(),
                action="trim",
                graph=GraphSnapshot.from_nx(self.graph),
                active_contig=self._get_active_contings(),
                extra={"trim_type": "tips"},
            )

            # Убираем пузыри и проверяем, конец ли это
            bubbles_was_removed = self._remove_bubbles(self.graph)
            next_step_is_another_block = False
            if (
                not transitives_was_removed
                and not tips_was_removed
                and not bubbles_was_removed
            ):
                trimming = False
                next_step_is_another_block = True

            yield AssemblerResponse(
                step=self.step_count(),
                action="trim",
                graph=GraphSnapshot.from_nx(self.graph),
                active_contig=self._get_active_contings(),
                next_step_is_another_block=next_step_is_another_block,
                extra={"trim_type": "bubbles"},
            )

    # region main

    def run_assembly(self) -> Generator[AssemblerResponse]:
        """
        Основной метод-генератор. Возвращает снимок графа на каждом шаге слияния.
        """

        # Крутим пошаговую инициализацию:
        yield from self.initialize_graph_generator()

        # Крутим пошаговую очистку:
        if self.clean:
            yield from self.trim_graph_generator()

        # Для быстрого нахождения самого тяжелого ребра (максимального перекрытия) инициализируем кучу
        edge_heap = []
        for u, v, data in self.graph.edges(data=True):
            weight = data.get("weight", 0)
            heapq.heappush(edge_heap, (-weight, u, v))

        # Итеративный процесс сборки (упрощенный жадный алгоритм)
        while True:
            # Достаем самое тяжелое ребро из кучи
            valid_edge = None
            while edge_heap:
                neg_weight, u, v = heapq.heappop(edge_heap)
                # Проверяем, существует ли ребро в графе и совпадает ли его вес
                if (
                    self.graph.has_edge(u, v)
                    and self.graph[u][v].get("weight", 0) == -neg_weight
                ):
                    valid_edge = (u, v, -neg_weight)
                    break

            if not valid_edge:
                # Больше валидных рёбер нет
                break

            u, v, overlap = valid_edge

            u_properties = self.graph.nodes[u]
            v_properties = self.graph.nodes[v]

            # Сливаем последовательности узлов u и v
            seq_u = u_properties["seq"]
            seq_v = v_properties["seq"]
            merged_seq = seq_u + seq_v[overlap:]

            # Сливаем последовательности качества узлов u и v
            quality_u = u_properties["quality"]
            quality_v = v_properties["quality"]
            merged_quality = quality_u + quality_v[overlap:]

            # Увеличиваем счетчик слияний
            merges_count_u = u_properties["merges"]
            merges_count_v = v_properties["merges"]
            merges_count = merges_count_u + merges_count_v + 1

            # Создаем уникальный идентификатор для нового объединенного узла (контига)
            new_node_id = f"contig_{self.step_count.value + 1}"
            self.graph.add_node(
                new_node_id,
                seq=merged_seq,
                quality=merged_quality,
                length=len(merged_seq),
                merges=merges_count,
                status="contig",
            )

            edges = []
            # Перенаправляем входящие рёбра с u на новый узел и добавляем в кучу
            for pred in list(self.graph.predecessors(u)):
                if pred != v:
                    w = self.graph[pred][u]["weight"]
                    self.graph.add_edge(pred, new_node_id, weight=w)
                    heapq.heappush(edge_heap, (-w, pred, new_node_id))

                    edges.append((pred, new_node_id))

            # Перенаправляем исходящие рёбра с v на новый узел и добавляем в кучу
            for succ in list(self.graph.successors(v)):
                if succ != u:
                    w = self.graph[v][succ]["weight"]
                    self.graph.add_edge(new_node_id, succ, weight=w)
                    heapq.heappush(edge_heap, (-w, new_node_id, succ))

                    edges.append((new_node_id, succ))

            # Удаляем старые узлы-компоненты (ребра удалятся сами)
            self.graph.remove_node(u)
            self.graph.remove_node(v)

            # Отдаем текущее состояние графа в UI
            yield AssemblerResponse(
                step=self.step_count(),
                action="merge",
                graph=GraphSnapshot.from_nx(self.graph),
                active_contig=self._get_active_contings(),
                extra={
                    "merge_name": new_node_id,
                    "nodes": (u, v),
                    "edges": tuple(edges),
                },
            )

        # Финальный результат
        final_contigs = self._get_active_contings()

        self.result = final_contigs

        yield AssemblerResponse(
            step=self.step_count(),
            action="final",
            graph=GraphSnapshot.from_nx(self.graph),
            active_contig=self._get_active_contings(),
        )

    def restart_session(self) -> Generator[AssemblerResponse]:
        self.session = self.run_assembly()
        return self.session

    def get_actual_graph(self) -> AssemblerResponse:
        return AssemblerResponse(
            self.step_count(),
            "actualize",
            GraphSnapshot.from_nx(self.graph),
            self._get_active_contings(),
        )

    # endregion main
