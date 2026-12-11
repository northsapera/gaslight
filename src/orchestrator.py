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

from collections.abc import Callable
from pathlib import Path
from typing import cast

from PySide6.QtOpenGLWidgets import QOpenGLWidget
from smarteventbus import Event, EventBus, FlatDict, Handler

from src.assembler import *
from src.core.abstract_commands import *
from src.core.config import GraphShape
from src.core.graphsnapshot import *
from src.ui import *
from src.ui.core.customqgraphics import SceneRect
from src.utils.fastq_parser import parse_fastq


class Orchestrator:
    def __init__(self, bus: EventBus):
        self.bus = bus

        self._visualgraph_shape: GraphShape = "circle"

        self.window: MainApp | None = None

        self.engine: Engine | None = None
        self.input_path = Path()
        self.output_path = Path()

        self.descript_map: dict[AssemblerResponseTypes, Callable] = {
            "new_node": lambda response: InitReadCommand(
                graph=response.graph,
                new_read=response.extra["new_node"],
                message=f">>> Инициализация графа: нод {response.extra['new_node']}, осталось {response.extra.get('left')}",
            ),
            "init": lambda response: InitGraphCommand(
                graph=response.graph,
                shape="random",
                message=f">>> Инициализация графа: осталось {response.extra.get('left')} нод",
            ),
            "trim": lambda response: TrimGraphCommand(
                graph=response.graph,
                message=f"> Чистка графа; тип: {response.extra['trim_type']}",
            ),
            "merge": self._merge,
            "final": lambda response: Final(
                graph=response.graph,
                shape="circle",
                message=f">>> Слияние завершено!\n\n>=> Итог <=<\nКонтиги:\n{ ({name: properties['length'] for name, properties in response.graph.properties['nodes'].items()}) }",
            ),
            "actualize": lambda response: RefreshGraphCommand(
                shape=self._visualgraph_shape, graph=response.graph
            ),
        }

    def open(
        self,
        graphrect: SceneRect,
        overlaprect: SceneRect,
        cell_size: int,
        row_height: int,
    ):
        # Создаем view с помощью ассемблера
        graphview, overlapview = create_scene(
            self.bus,
            graphrect=graphrect,
            overlaprect=overlaprect,
            cell_size=cell_size,
            row_height=row_height,
        )

        # Оптимизация
        graphview.setViewport(QOpenGLWidget())
        graphview.setOptimizationFlag(
            graphview.OptimizationFlag.DontAdjustForAntialiasing, True
        )

        self.window = MainApp(
            graphview=graphview,
            overlapview=overlapview,
        )

        # Подписываем
        self.bus.subscribe(
            "ABSTRACT_COMMAND",
            Handler(
                func=lambda command: (
                    self.window.bridge.signal_log.emit(getattr(command, "message", ">"))
                    if self.window is not None
                    else None
                )
            ),
        )
        self.bus.subscribe(
            "START",
            Handler(
                func=lambda: (
                    self.window.bridge.signal_log.emit(">>>>> ЗАПУСК <<<<<")
                    if self.window is not None
                    else None
                )
            ),
        )

        self.bus.subscribe("START", Handler(func=self.start))
        self.bus.subscribe("ENGINE_RESPONSE", Handler(func=self.descript))
        self.bus.subscribe("VISUAL_SIGNAL", Handler(func=self.manual_entry))
        self.bus.subscribe("FINAL", Handler(func=self.save_output))

        self.window.showMaximized()

    def start(
        self,
        path: str | Path,
    ):
        self.input_path = Path(path)
        self.output_path = self.input_path.with_stem(
            f"{self.input_path.stem}_assembled"
        )

        reads = parse_fastq(path)

        assembler_config = AssemblerConfig(
            reads, min_overlap=10, chunk_k=3, min_chunks=2, in_out_degrees=1
        )
        # Создаем движок с помощью ассемблера
        self.engine = create_engine(self.bus, config=assembler_config)

    def save_output(self, graph: GraphSnapshot):
        c_result = []
        if graph:
            for name, contig in graph.properties["nodes"].items():
                c_result.append(
                    f"@{name.strip('@')}\n{contig['seq']}\n+\n{contig['quality']}"
                )

        c_txt = "\n".join(c_result)

        with open(self.output_path, "w") as f:
            f.write(c_txt)

    @staticmethod
    def _merge(response: AssemblerResponse) -> AbstractCommand:
        contig_name = cast(str, response.extra["merge_name"])
        merges_nodes = cast(tuple[str], response.extra["nodes"])
        merges_edges = cast(tuple[tuple[str, str], ...], response.extra["edges"])
        graph = response.graph.properties
        command = MergeNodesCommand(
            nodes={
                contig_name: (
                    list(merges_nodes),
                    graph["nodes"][contig_name],
                )
            },
            edges={
                contig_name: [(t[0], t[1], graph["edges"][t]) for t in merges_edges]
            },
            message=f"> Слияние нод: {merges_nodes}",
        )

        return command

    def manual_entry(self, signal: str, shape):
        self._visualgraph_shape = shape
        if signal == "REFRESH":
            return Event(
                name="ENGINE_SIGNAL",
                meta=FlatDict(signal="_actualize"),
            )

    def descript(self, response: AssemblerResponse):
        command: AbstractCommand | None = self.descript_map[response.action](response)

        events = []

        if command:
            events.append(Event(name="ABSTRACT_COMMAND", kwargs={"command": command}))

        if response.next_step_is_another_block:
            pass

        if response.action == "final":
            events.append(
                Event(name="FINAL", kwargs={"graph": response.graph}),
            )

        return events
