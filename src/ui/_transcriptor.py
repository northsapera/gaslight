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

"""
Транскриптор-драйвер, переводящий абстрактные верхнеуровневые команды в задачи графического движка.
Инкапсулирует в себе логику команд.
"""

from __future__ import annotations

import asyncio
import itertools
import math
import random
import threading
import traceback
import warnings
from collections.abc import Callable, Hashable, Sequence
from random import uniform
from types import MappingProxyType
from typing import Any, TypedDict, cast

from smarteventbus import Event

from src.core.abstract_commands import *
from src.core.config import GraphShape, LayoutType, all_layouts, glayouts
from src.core.graphsnapshot import *
from src.ui.core.customqgraphics import SceneCache, VisualizationContainer
from src.ui.overlap_animation._animation_calculator import (
    calculate_init_ways_and_positions,
    layout_staircase_graph,
)
from src.ui.overlap_animation._visualoverlap import ReadDraft
from src.ui.overlap_animation.overlap_animation_config import overlap_visual_map
from src.ui.visualizer._visualgraph import (
    EdgeDraft,
    ExtraFigureDraft,
    NodeDraft,
)
from src.ui.visualizer.visualizer_config import (
    MicroloadingVisual,
    create_layout_settings,
    graph_visual_map,
)
from src.utils.graphlayout import layout_coords
from src.utils.hexchanger import argb


class SyncResult(TypedDict):
    is_diff: bool
    _graph: tuple[
        dict[str, dict[str, Hashable]], dict[tuple[str, str], dict[str, Hashable]]
    ]
    _visual: tuple[set[str], set[tuple]]


class MicroloadingDict(TypedDict):
    flag: asyncio.Event
    objs: list[set[str]]


class Transcriptor:
    """
    Транскриптор, переводящий абстрактные команды в состояния объектов для графического движка VisualGraph.
    Инкапсулирует в себе верхнеуровневую анимацию. Кладет состояния в переданный контейнер.
    Верхнеуровневая анимация строится на асинхронном программировании состояний. Должен запускаться в асинхронном потоке.

    > **Внимание!**\n
    > В архитектуре `Шина событий -> Транскриптор -> VisualGraph` транскриптор является *слабым звеном*.\n
    > Так как транскриптор для построения состояний использует внутренние переменные, а поток выполнения методов\
      транскрипции зависит от шины событий, для избежания состояния гонки **не следует изменять состояния внутренних\
      переменных или вызывать методы вручную из иных потоков**. Следует строить внешнюю обработку так, чтобы\
      **никакие другие модули и классы, кроме адреса инициализации транскриптора, не знали о его существовании**.\n
    > *Строго рекомендуется **никогда не создавать транскриптор вручную** вне функции-ассемблера.*
    """  # TODO: Исправить докстринги

    def __init__(
        self,
        graph_scene_cache: SceneCache,
        graph_container: VisualizationContainer,
        overlap_scene_cache: SceneCache,
        overlap_container: VisualizationContainer,
        seed: int = 42,
    ):
        self.graph_scene_cache = graph_scene_cache
        self.graph_container = graph_container
        self.overlap_scene_cache = overlap_scene_cache
        self.overlap_container = overlap_container

        self.abs_command_map: dict[type[AbstractCommand], Callable] = {
            InitReadCommand: self.init_read,
            InitGraphCommand: self.init_graph,
            TrimGraphCommand: self.trim_graph,
            RefreshGraphCommand: self.refresh_graph,
            MergeNodesCommand: self.merge,
            TakeGraphWayCommand: self.take_way,
            AlignmentCommand: self.alignment,
            Final: self.final,
        }
        self.ext_command_map: dict[type[ExtraCommand], Callable] = {
            PosZoom: self.poszoom,
        }

        self.microloading_counts = itertools.count()
        self.microloading_flags: dict[str, MicroloadingDict] = {}

        self.reads_layout: dict[str, tuple[float, float]] = {}

        self.rand = random.Random(seed)

    @staticmethod
    async def _execute(command, command_map):
        data = command.to_dict()

        func = command_map[type(command)](**data)

        try:
            result = await func

            return result
        except Exception:  # noqa: BLE001
            error_traceback_string = traceback.format_exc()
            warnings.warn(
                f"\nПроизошла ошибка исполнения команды {command.__class__.__name__}:\n\n{error_traceback_string}"
            )

    async def transcript(self, command: AbstractCommand):
        return await self._execute(command, self.abs_command_map)

    async def do(self, command: ExtraCommand):
        return await self._execute(command, self.ext_command_map)

    async def launch(self, command: AbstractCommand | ExtraCommand):
        if isinstance(command, AbstractCommand):
            return await self.transcript(command)
        elif isinstance(command, ExtraCommand):
            return await self.do(command)
        else:
            warnings.warn(f"Received the wrong command {command}!")

    # region Получение объектов сцены

    def _get_names(self, elements: dict | MappingProxyType) -> list[str]:
        return list(elements)

    def _objects(
        self, cache: SceneCache
    ) -> MappingProxyType[str, MappingProxyType[str, Any]]:
        return cache.objects

    def _objects_names(self, cache: SceneCache) -> list[str]:
        return self._get_names(self._objects(cache=cache))

    @property
    def _nodes(self) -> MappingProxyType[str, MappingProxyType[str, Any]]:
        return MappingProxyType(
            {
                k: v
                for k, v in self._objects(cache=self.graph_scene_cache).items()
                if v["object_type"] == "Node" and v["alive"] == True
            }
        )

    @property
    def _nodes_names(self) -> list[str]:
        return self._get_names(self._nodes)

    @property
    def _edges(self) -> MappingProxyType[str, MappingProxyType[str, Any]]:
        return MappingProxyType(
            {
                k: v
                for k, v in self._objects(cache=self.graph_scene_cache).items()
                if v["object_type"] == "Edge" and v["alive"] == True
            }
        )

    @property
    def _edges_names(self) -> list[str]:
        return self._get_names(self._edges)

    @property
    def _reads(self) -> MappingProxyType[str, MappingProxyType[str, Any]]:
        return MappingProxyType(
            {
                k: v
                for k, v in self._objects(cache=self.overlap_scene_cache).items()
                if v["object_type"] == "Read" and v["alive"] == True
            }
        )

    @property
    def _reads_names(self) -> list[str]:
        return self._get_names(self._reads)

    # endregion Получение объектов сцены

    # region Вспомогательные функции

    def check_synchronization(
        self, graph: GraphSnapshot
    ) -> tuple[SyncResult, SyncResult]:
        graph_nodes: dict[str, dict[str, Hashable]] = graph.properties["nodes"]
        graph_edges: dict[tuple, dict[str, Hashable]] = graph.properties["edges"]

        graph_nodes_set = set(graph.nodes)
        graph_edges_set = set(graph.edges)

        visual_nodes: set[str] = set(self._nodes_names)
        visual_edges: set[tuple] = {
            (e["source_node_name"], e["target_node_name"]) for e in self._edges.values()
        }

        visual_reads: set[str] = set(self._reads_names)

        unq_graph_nodes = graph_nodes_set - visual_nodes
        unq_graph_edges = graph_edges_set - visual_edges
        unq_visual_nodes = visual_nodes - graph_nodes_set
        unq_visual_edges = visual_edges - graph_edges_set

        unq_graph_reads = graph_nodes_set - visual_reads
        unq_visual_reads = visual_reads - graph_nodes_set

        unq_graph_nodes_wp = {
            k: v for k, v in graph_nodes.items() if k in unq_graph_nodes
        }
        unq_graph_edges_wp = {
            k: v for k, v in graph_edges.items() if k in unq_graph_edges
        }

        unq_graph_reads_wp = {
            k: v for k, v in graph_nodes.items() if k in unq_graph_reads
        }

        graph_is_diff = bool(
            unq_graph_nodes or unq_graph_edges or unq_visual_nodes or unq_visual_edges
        )
        overlap_is_diff = bool(unq_graph_reads or unq_visual_reads)

        return {
            "is_diff": graph_is_diff,
            "_graph": (unq_graph_nodes_wp, unq_graph_edges_wp),
            "_visual": (unq_visual_nodes, unq_visual_edges),
        }, {
            "is_diff": overlap_is_diff,
            "_graph": (unq_graph_reads_wp, {}),
            "_visual": (unq_visual_reads, set()),
        }  # TODO: Переделать SyncResult gод новые реалии (появление новой сцены)

    def get_random_position(
        self, cache: SceneCache, scale: float = 1
    ) -> tuple[float, float]:
        x = (
            self.rand.randint(
                round(cache.rect["left"]),
                round(cache.rect["right"]),
            )
            - cache.center[0]
        ) * scale + cache.center[0]
        y = (
            self.rand.randint(
                round(cache.rect["top"]),
                round(cache.rect["bottom"]),
            )
            - cache.center[1]
        ) * scale + cache.center[1]

        return (x, y)

    def _get_graph_coords(
        self, graph: GraphSnapshot, shape: LayoutType
    ) -> dict[str, tuple[float, float]] | None:

        nods_coords = layout_coords(
            graph=graph,
            layout_type=shape,
            edge_attributes={"weight"},
            **create_layout_settings(
                shape,
                center=self.graph_scene_cache.center,
                scale=800.0,
                k=1,
                radius=500,  # TODO: Заменить точные значения на расчет
            ).to_dict(),
        )

        return nods_coords

    # endregion Вспомогательные функции

    # region Аниматики

    # region - возвращающие

    def _get_center(
        self, points: list[tuple[float, float]] | set[tuple[float, float]]
    ) -> tuple[float, float]:
        """Возвращает центральную точку для списка точек."""
        if not points:
            return (0, 0)

        n = len(points)
        sum_x = sum(p[0] for p in points)
        sum_y = sum(p[1] for p in points)

        return (sum_x / n, sum_y / n)

    def _distribute_on_circle(
        self,
        names: set | list,
        center: tuple[float, float],
        radius: float,
        n: int,
    ) -> tuple[list[tuple[float, float]], dict[str, int]]:
        """
        Равномерно распределяет набор нод по вершинам n-угольника.
        Возвращает список координат вершин и словарь начальных индексов для каждого объекта.
        """
        names_list = list(names)
        num_objects = len(names_list)
        cx, cy = center

        if not names_list or n < 3:
            return [], {}

        # Вычисляем вершины n-угольника вокруг центра
        vertices = [
            (
                cx + radius * math.cos(2 * math.pi * j / n),
                cy + radius * math.sin(2 * math.pi * j / n),
            )
            for j in range(n)
        ]

        # Равномерно распределяем начальные индексы вершин для каждого объекта
        object_indices = {
            name: int((i * n) / num_objects) % n for i, name in enumerate(names_list)
        }

        return vertices, object_indices

    def _distribute(
        self,
        names: set[str] | list[str],
        shape: GraphShape,
        graph: GraphSnapshot | None,
        graph_coords: dict[str, tuple[float, float]] | None,
    ) -> dict:

        if shape not in all_layouts:
            raise ValueError(
                f"An unknown point-refresh type `{shape}` was passed! Available types: {all_layouts}."
            )

        if shape in glayouts:
            if graph is None:
                raise ValueError(
                    "When refreshing points using the 'graph' type, you must provide a graph!"
                )
            if graph_coords is None:
                raise ValueError(
                    "When refreshing points using the 'graph' type, you must provide graph nodes coords!"
                )

            # Распределение графом
            else:
                try:
                    targets = {n: {"point": coord} for n, coord in graph_coords.items()}

                    return targets

                except KeyError:
                    warnings.warn(
                        "When rendering a 'graph' type, you must provide a snapshot of the graph that includes `pos: tuple[float, float]` properties for all nodes! The nodes will be arranged in a circle."
                    )

        # Если дошли сюда, то распределяем по кругу базовым методом
        circle_settings = create_layout_settings(
            shape="circle",
            center=self.graph_scene_cache.center,
            radius=round(
                min(
                    self.graph_scene_cache.rect["width"] // 2,
                    self.graph_scene_cache.rect["height"] // 2,
                    500,  # TODO: Придумать, как лучше пробрасывать радиус (может, ввести self.look_size в качестве базового отсчета)
                )
            ),
        ).to_dict()

        vertices, object_indices = self._distribute_on_circle(names, **circle_settings)

        if not vertices:
            raise RuntimeError(
                "Error – there are no vertices in the circular distribution!"
            )

        targets = {name: {"point": vertices[object_indices[name]]} for name in names}

        return targets

    # endregion - возвращающие

    # region - рисующие

    def add_elements(self, objects: Sequence[NodeDraft | EdgeDraft]):
        self.graph_container.add_elements(objects)

    def remove_elements(self, objects: set[str]):
        self.graph_container.remove_elements(objects)

    def synchronize_graph(self, elements: SyncResult):
        elements_to_add = elements["_graph"]
        elements_to_remove = elements["_visual"]

        nodes_names_to_add: dict[str, dict[str, Any]] = elements_to_add[0]
        nodes_names_to_remove = elements_to_remove[0]

        edges_tuples_to_add: dict[tuple[str, str], dict[str, Any]] = elements_to_add[1]
        edges_tuples_to_remove = elements_to_remove[1]

        edges_tuples_to_remove_cleaned = set()
        for edge_tuple in edges_tuples_to_remove:
            if not (
                edge_tuple[0] in nodes_names_to_remove
                or edge_tuple[1] in nodes_names_to_remove
            ):
                edges_tuples_to_remove_cleaned.add(edge_tuple)

        nodes_to_add = []
        for n, properties in nodes_names_to_add.items():
            node_conf = (
                graph_visual_map[properties.get("status", "read")]
                .create_visual(**properties)
                .to_dict()
            )

            x, y = self.get_random_position(cache=self.graph_scene_cache, scale=0.3)

            nodes_to_add.append(
                NodeDraft(
                    name=n,
                    x=x,
                    y=y,
                    **node_conf,
                )
            )

        edges_to_add = []
        for t, properties in edges_tuples_to_add.items():
            edge_conf = (
                graph_visual_map[properties.get("status", "standartedge")]
                .create_visual(**properties)
                .to_dict()
            )

            edges_to_add.append(
                EdgeDraft(
                    name=f"{t[0]}__{t[1]}",
                    source_node_name=t[0],
                    target_node_name=t[1],
                    **edge_conf,
                )
            )

        edges_names_to_remove = set()
        for t in edges_tuples_to_remove_cleaned:
            edges_names_to_remove.update(
                {
                    k
                    for k, v in self._edges.items()
                    if v["source_node_name"] == t[0] and v["target_node_name"] == t[1]
                }
            )

        self.graph_container.add_elements(nodes_to_add + edges_to_add)
        self.graph_container.remove_elements(
            nodes_names_to_remove | edges_names_to_remove
        )

    async def synchronize_overlap(
        self, elements: SyncResult, graph: GraphSnapshot | None
    ):
        elements_to_add: dict[str, dict[str, Any]] = elements["_graph"][0]
        elements_to_remove = elements["_visual"][0]

        reads_to_add = []
        for n, properties in elements_to_add.items():
            read_conf = (
                overlap_visual_map[properties.get("status", "read")]
                .create_visual(**properties)
                .to_dict()
            )
            reads_to_add.append(ReadDraft(name=n, x=0, y=-10, **read_conf))

        self.overlap_container.add_elements(reads_to_add)
        self.overlap_container.remove_elements(elements_to_remove)

        if graph is not None:
            layout = layout_staircase_graph(graph=graph)
            self.reads_layout = layout

            await asyncio.sleep(1)

            self.overlap_container.change_elements(
                {n: {"point": p} for n, p in self.reads_layout.items()}
            )

    def gather_at_point(
        self,
        names: set | list | None,
        point: tuple[float, float] | None = None,
    ):
        if names is None:
            names = self._nodes_names

        if point is None:
            pos = [self._objects(cache=self.graph_scene_cache)[n]["pos"] for n in names]
            point = self._get_center(pos)

        targets = {name: {"point": point} for name in names}

        self.graph_container.change_elements(targets)

    async def circle_movement(
        self,
        names: set | list | None,
        center: tuple[float, float],
        radius: float,
        speed: float,
        n: int,
        flag: asyncio.Event,
    ):
        if names is None:
            names = self._nodes_names

        names_list = list(names)

        # Получаем расстановку
        vertices, object_indices = self._distribute_on_circle(
            names_list, center, radius, n
        )

        if not vertices:
            return

        # Вычисляем длину стороны n-угольника для расчета времени шага
        edge_length = 2 * radius * math.sin(math.pi / n)

        # Время задержки между шагами (в секундах) исходя из скорости (ед/сек)
        step_interval = (edge_length / speed) if speed > 0 else 0.05

        try:
            # Ждем, пока флаг не станет True (если он уже True, пойдет дальше)
            await flag.wait()

            # Проверяем флаг через .is_set()
            while flag.is_set():
                # Формируем словарь целевых точек для контейнера
                targets = {
                    name: {"point": vertices[object_indices[name]]}
                    for name in names_list
                }

                # Передаем состояния в потокобезопасный контейнер
                self.graph_container.change_elements(targets)

                # Ждем перед следующим шагом
                await asyncio.sleep(step_interval)

                # Сдвигаем каждый объект на следующую вершину многоугольника
                for name in names_list:
                    object_indices[name] = (object_indices[name] + 1) % n

        except asyncio.CancelledError:  # noqa: TRY203
            raise

    async def loading(
        self,
        names: set | list | None,
        center: tuple[float, float],
        radius: float,
        speed: float,
        n: int,
        time: float | None,
        flag: asyncio.Event | None = None,
    ):
        external = True
        if flag is None:
            flag = asyncio.Event()
            external = False
            flag.set()

        task = asyncio.create_task(
            self.circle_movement(
                names=names, center=center, radius=radius, speed=speed, n=n, flag=flag
            )
        )

        if external:
            pass

        if time is not None:
            await asyncio.sleep(time)
        elif not external:
            warnings.warn(
                "The loading animation must specify a time, or a third flag must be provided!"
            )

        flag.clear()

        await task

        self.gather_at_point(names=names, point=center)

    async def _merge_overlap(
        self,
        merge_name: str,
        node_cont: tuple[list[str], dict],
    ):
        print(node_cont)
        node_group, merge_node_properties = node_cont

        u = node_group[0]
        v = node_group[-1]

        ux, uy = cast(tuple[float, float], self._reads[u]["pos"])
        vx, vy = cast(tuple[float, float], self._reads[v]["pos"])

        read_conf = (
            overlap_visual_map[merge_node_properties.get("status", "contig")]
            .create_visual(**merge_node_properties)
            .to_dict()
        )
        read = ReadDraft(name=merge_name, x=ux, y=uy, **read_conf)

        self.overlap_container.change_elements({v: {"point": (vx, uy)}})

        await asyncio.sleep(4)

        self.overlap_container.remove_elements(set(node_group))
        self.overlap_container.add_elements([read])

    async def _merge(
        self,
        merge_name: str,
        node_cont: tuple[list[str], dict],
        new_edges: list[tuple[str, str, dict]],
    ):

        node_group, merge_node_properties = node_cont

        asyncio.create_task(
            self._merge_overlap(merge_name=merge_name, node_cont=node_cont)
        )

        # Получаем центр между группой точек
        pos = [self._nodes[n]["pos"] for n in node_group]
        center = self._get_center(pos)

        # Начинаем их сдвигать вместе
        self.graph_container.change_elements({n: {"point": center} for n in node_group})

        await asyncio.sleep(1)

        # Убиваем старые ноды и добавляем смердженный
        self.graph_container.remove_elements(set(node_group))
        node_conf = (
            graph_visual_map[merge_node_properties.get("status", "contig")]
            .create_visual(**merge_node_properties)
            .to_dict()
        )
        self.graph_container.add_elements(
            [NodeDraft(name=merge_name, x=center[0], y=center[1], **node_conf)]
        )

        # Добавляем новые ребра к смердженному ноду. Старые ребра удалять не нужно - они умрут сами вместе со старыми нодами
        edges = []
        for t in new_edges:
            edge_conf = (
                graph_visual_map[t[2].get("status", "standartedge")]
                .create_visual(**t[2])
                .to_dict()
            )
            edges.append(
                EdgeDraft(
                    name="__".join(t[0:2]),
                    source_node_name=t[0],
                    target_node_name=t[1],
                    **edge_conf,
                )
            )

        self.graph_container.add_elements(edges)

    async def _stop_microloading(self, event: asyncio.Event, names: list[set[str]]):
        event.clear()
        await asyncio.sleep(0.5)

        for n in names:
            self.gather_at_point(names=n, point=None)

            await asyncio.sleep(0.5)

            self.graph_container.remove_elements(elements=n)

    async def start_microloading(
        self,
        target: str | tuple[float, float] | None = None,
        flag_id: str | None = None,
    ) -> int:
        n = 3  # TODO: Убрать точные значения вынести наружу
        k = 3
        r = 70
        s = 200

        count = next(self.microloading_counts)

        if target is None:
            target = self.graph_scene_cache.center
        elif isinstance(target, str):
            target = cast(
                tuple[float, float],
                self._objects(cache=self.graph_scene_cache)[target]["pos"],
            )

        if flag_id is not None:
            microloading_flag = (
                self.microloading_flags[flag_id]["flag"]
                if flag_id in self.microloading_flags
                else asyncio.Event()
            )
        else:
            flag_id = f"auto_flag_id_({count})"
            microloading_flag = asyncio.Event()

        microloading_flag.set()

        circles = []
        new_radiuses = {}
        for i in range(k):
            name = f"ml_{count}_{i}"
            circles.append(
                ExtraFigureDraft(
                    name=name,
                    x=target[0],
                    y=target[1],
                    **MicroloadingVisual(radius=0).to_dict(),
                )
            )
            new_radiuses.update({name: {"radius": MicroloadingVisual.radius}})

        self.graph_container.add_elements(circles)

        await asyncio.sleep(0.5)

        names = set(new_radiuses)

        self.graph_container.change_elements(new_radiuses)
        asyncio.create_task(
            self.circle_movement(
                names=names,
                center=target,
                radius=r,
                speed=s,
                n=n,
                flag=microloading_flag,
            )
        )

        flag_dict = self.microloading_flags.get(flag_id, None)
        if flag_dict is not None:
            flag_dict["objs"].append(names)
        else:
            self.microloading_flags.update(
                {flag_id: MicroloadingDict(flag=microloading_flag, objs=[names])}
            )

        return count

    async def stop_microloading(self, microloading: str | None = None):
        if microloading is None:
            microloadings = list(self.microloading_flags.values())
            self.microloading_flags = {}
        else:
            microloadings = [self.microloading_flags[microloading]]
            self.microloading_flags.pop(microloading)

        tasks = [
            self._stop_microloading(event=microload["flag"], names=microload["objs"])
            for microload in microloadings
        ]
        await asyncio.gather(*tasks)

    async def poszoom(self, zoom: float):
        self.graph_container.change_elements(
            {
                n: {
                    "point": (
                        round(
                            (p["pos"][0] - self.graph_scene_cache.center[0]) * zoom
                            + self.graph_scene_cache.center[0]
                        ),
                        round(
                            (p["pos"][1] - self.graph_scene_cache.center[1]) * zoom
                            + self.graph_scene_cache.center[1]
                        ),
                    )
                }
                for n, p in self._nodes.items()
            }
        )

    # endregion - рисующие

    # endregion Аниматики

    # region Программатор

    async def init_read(self, graph: GraphSnapshot, new_read: str, *args, **kwargs):
        edge_tuples = list(graph.edges)

        node_properties: dict[str, Any] = graph.properties["nodes"][new_read]
        node_conf = (
            graph_visual_map[node_properties.get("status", "read")]
            .create_visual(**node_properties)
            .to_dict()
        )

        x, y = self.get_random_position(cache=self.graph_scene_cache, scale=0.25)

        node = NodeDraft(
            name=new_read,
            x=x,
            y=y,
            **node_conf,
        )

        read_conf = (
            overlap_visual_map[node_properties.get("status", "read")]
            .create_visual(**node_properties)
            .to_dict()
        )
        read = ReadDraft(
            name=new_read, x=0, y=-1, **read_conf
        )  # TODO: Возможно изменить координаты

        self.graph_container.add_elements([node])
        self.overlap_container.add_elements([read])

        overlap_animation_plan = calculate_init_ways_and_positions(
            graph=graph, new_node=new_read
        )
        self.reads_layout = overlap_animation_plan.result_positions

        for way in overlap_animation_plan.ways:
            await asyncio.sleep(0.1)
            self.overlap_container.change_elements(
                {
                    new_read: {
                        "parent_name": way.anchor,
                    }
                }
            )
            await asyncio.sleep(1)

            positions = way.positions

            for step in way.steps:
                point = (positions[step], 0.5)

                self.overlap_container.change_elements({new_read: {"point": point}})
                await asyncio.sleep(4 if step in ["overlap"] else 2)

            if way.edge not in edge_tuples:
                warnings.warn("Code 03")  # TODO: Добавить предупреждение
                continue

            edge_properties: dict[str, Any] = graph.properties["edges"][way.edge]
            edge_conf = (
                graph_visual_map[edge_properties.get("status", "standartedge")]
                .create_visual(**edge_properties)
                .to_dict()
            )

            self.graph_container.add_elements(
                [
                    EdgeDraft(
                        name="__".join(way.edge),
                        source_node_name=way.edge[0],
                        target_node_name=way.edge[1],
                        **edge_conf,
                    )
                ]
            )

        await asyncio.sleep(0.5)

        await self.overlap_container.change_by_steps(
            [
                {
                    new_read: {
                        "parent_name": None,
                    }
                },
                {
                    n: {"point": coords}
                    for n, coords in self.reads_layout.items()
                    if self._reads[n]["parent_name"] is None
                },
                {new_read: {"point": self.reads_layout[new_read]}},
            ],
            pause=1,
        )

        await asyncio.sleep(1)

    async def init_graph(
        self, graph: GraphSnapshot, shape: GraphShape, *args, **kwargs
    ):
        node_names = list(graph.nodes)
        edge_tuples = list(graph.edges)

        if shape not in all_layouts:
            warnings.warn(
                f"An unknown point-refresh type `{shape}` was passed! The nodes will be arranged in a circle."
            )
            shape = "circle"

        nods_coords = None
        if shape in glayouts and graph is not None:
            nods_coords = self._get_graph_coords(graph=graph, shape=shape)  # type: ignore (shape in glayouts)

        targets = self._distribute(
            names=node_names, shape=shape, graph=graph, graph_coords=nods_coords
        )

        nodes = []
        for n in node_names:
            node_properties: dict[str, Any] = graph.properties["nodes"][n]
            node_conf = (
                graph_visual_map[node_properties.get("status", "read")]
                .create_visual(**node_properties)
                .to_dict()
            )

            nodes.append(
                NodeDraft(
                    name=n,
                    x=targets[n]["point"][0],
                    y=targets[n]["point"][1],  # TODO: Может немного упростить
                    **node_conf,
                )
            )

        edges = []
        for t in edge_tuples:
            edge_properties: dict[str, Any] = graph.properties["edges"][t]
            edge_conf = (
                graph_visual_map[edge_properties.get("status", "standartedge")]
                .create_visual(**edge_properties)
                .to_dict()
            )

            edges.append(
                EdgeDraft(
                    name="__".join(t),
                    source_node_name=t[0],
                    target_node_name=t[1],
                    **edge_conf,
                )
            )

        self.graph_container.add_elements(nodes)
        self.graph_container.add_elements(edges)

    async def trim_graph(self, graph: GraphSnapshot, *args, **kwargs):
        graph_diff, overlap_diff = self.check_synchronization(graph=graph)
        trimmed = graph_diff["_visual"]

        self.graph_container.change_elements(
            {node: {"color": argb("#FF000096")} for node in trimmed[0]}
        )  # TODO: Заменить точные, вынести наружу
        self.graph_container.change_elements(
            {"__".join(edge): {"color": argb("#1100FFC1")} for edge in trimmed[1]}
        )

        await asyncio.sleep(2.5)

        self.synchronize_graph(graph_diff)
        await self.synchronize_overlap(overlap_diff, graph=None)

    async def refresh_graph(
        self, shape: GraphShape, graph: GraphSnapshot | None = None, *args, **kwargs
    ):
        # Еcли передан граф, проверяем синхронизацию
        if graph is not None:
            graph_diff, overlap_diff = self.check_synchronization(graph=graph)

            if graph_diff["is_diff"]:
                warnings.warn(
                    f"A desynchronization of objects between the graph and the scene has been detected! Differences: only scene - {graph_diff['_visual']}; only graph - {set(graph_diff['_graph'][0]), set(graph_diff['_graph'][1])}"
                )

                try:
                    self.synchronize_graph(graph_diff)

                except Exception as e:  # noqa: BLE001
                    warnings.warn(
                        f"Cannot resolve the desynchronization conflict! The nodes will be arranged in a circle. Error: {e}"
                    )
                    shape = "circle"

            await self.synchronize_overlap(overlap_diff, graph=graph)

        # Если переданная форма неправильная
        if shape not in all_layouts:
            warnings.warn(
                f"An unknown point-refresh type `{shape}` was passed! The nodes will be arranged in a circle."
            )
            shape = "circle"

        # Если указан тип "граф", но граф не передан
        if shape in glayouts and graph is None:
            warnings.warn(
                "When refreshing points using the 'graph' type, you must provide a graph! The nodes will be arranged in a circle."
            )
            shape = "circle"

        names = set(self._nodes_names)

        nods_coords = None
        if shape in glayouts and graph is not None:
            nods_coords = self._get_graph_coords(graph=graph, shape=shape)  # type: ignore (shape in glayouts)

        targets = self._distribute(
            names=names, shape=shape, graph=graph, graph_coords=nods_coords
        )

        self.graph_container.change_elements(targets)

    async def merge(
        self,
        nodes: dict[str, tuple[list[str], dict]],
        edges: dict[str, list[tuple[str, str, dict]]],
        *args,
        **kwargs,
    ):
        """
        Сливание двух нод в одну. Cпособен обрабатывать пакетом.
        Внимание! В пакетной отрисовке отрисовка происходит конкурентно, что может приводить к состоянию гонки
        в ситуации, кода одна merge-нода является якорем для ребер другой. Рекомендуется сливать поодиночке.
        Не следует сливать чаще раза в кадр.
        """

        if not nodes:
            return

        tasks = [
            self._merge(
                merge_name=merge_name,
                node_cont=node_cont,
                new_edges=edges[merge_name],
            )
            for merge_name, node_cont in nodes.items()
        ]
        await asyncio.gather(*tasks)

    async def take_way(self, *args, **kwargs):
        pass

    async def alignment(self, *args, **kwargs):
        pass

    async def final(self, graph: GraphSnapshot, *args, **kwargs):

        await asyncio.sleep(2)
        graph_diff, overlap_diff = self.check_synchronization(graph=graph)
        self.synchronize_graph(graph_diff)
        await self.synchronize_overlap(overlap_diff, graph=graph)

        await asyncio.sleep(2)
        await self.refresh_graph(shape="circle", graph=graph)

    # endregion Программатор
