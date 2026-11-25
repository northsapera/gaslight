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

import asyncio
import sys
import warnings
from collections.abc import Callable
from pathlib import Path
from typing import cast

from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtWidgets import (
    QApplication,
)
from smarteventbus import (
    Event,
    EventBus,
    FlatDict,
    Handler,
    bus,
    register,
    subscribe_to,
)

from src.assembler import *
from src.core.abstract_commands import *
from src.core.config import GraphShape, Sequence
from src.core.graphsnapshot import *
from src.ui import *
from src.utils.fastq_parser import parse_fastq

warnings.filterwarnings(
    "ignore"
)  # TODO:  Перестать игнорировать ворнинги, переделать init транскриптора на пошаговое добавление нод


@subscribe_to(bus, "ENGINE_RESPONSE")
@register()
def _print(message):
    print(message)


class Orchestrator:
    def __init__(self, bus: EventBus):
        self.descript_map: dict[AssemblerResponseTypes, Callable] = {
            "init": lambda response: InitGraphCommand(
                graph=response.graph,
                shape="random",
                message=f">>> Инициализация графа: осталось {response.extra.get('left')} нод",
            ),
            "trim": lambda response: TrimGraphCommand(
                graph=response.graph,
                message=f"> Чистка графа; тип: {response.extra['trim_type']}",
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
            "actualize": lambda response: None,
        }

        self.graph_snapshot = None

        bus.subscribe("ENGINE_RESPONSE", Handler(func=self.descript))
        bus.subscribe("VISUAL_SIGNAL", Handler(func=self.manual_entry))
        bus.subscribe(
            "_DREFRESH_", Handler(func=self._deffered_refresh, strict_order=False)
        )

    def manual_entry(self, signal: str, shape):
        if signal == "REFRESH":
            return Event(
                name="ENGINE_SIGNAL",
                meta=FlatDict(signal="_actualize"),
            ), Event(name="_DREFRESH_", kwargs={"shape": shape})

    async def _deffered_refresh(self, shape: GraphShape, time: float = 0.5):
        print("Запускаю отложенный рефреш...")
        await asyncio.sleep(time)
        if self.graph_snapshot is not None:
            return Event(
                name="ABSTRACT_COMMAND",
                kwargs={
                    "command": RefreshGraphCommand(
                        shape=shape, graph=self.graph_snapshot
                    )
                },
            )

    def _merge(self, response: AssemblerResponse) -> AbstractCommand:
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
            message=f"> Слияние нод: {merges_nodes}",
        )

        return command

    def descript(self, response: AssemblerResponse):

        self.graph_snapshot = response.graph

        command: AbstractCommand | None = self.descript_map[response.action](response)

        if response.next_step_is_another_block:
        if response.next_step_is_another_block:
            return Event(name="ABSTRACT_COMMAND", kwargs={"command": command}), Event(
                name="_DREFRESH_",
                kwargs={"shape": "kamada_kawai", "graph": response.graph},
                name="_DREFRESH_",
                kwargs={"shape": "kamada_kawai", "graph": response.graph},
            )

        if response.action == "final":
            return Event(name="ABSTRACT_COMMAND", kwargs={"command": command}), Event(
                name="FINAL", kwargs={"graph": response.graph}
            )

        if command:
            return Event(name="ABSTRACT_COMMAND", kwargs={"command": command})


def launch():
    # ========================================================================================
    input_path = Path("local/region_subset_trimmed_50.fastq")
    output_path = Path("local/assembled_region_subset_trimmed_50.fastq")
    # ========================================================================================

    reads = parse_fastq(input_path)

    bus.start()

    app = QApplication(sys.argv)

    # Создаем сцену с помощью ассемблера
    graphview = create_scene(
        bus,
        0,
        0,
        20000,
        20000,
    )
    # Создаем движок с помощью ассемблера
    engine = create_engine(
        bus, reads, min_overlap=10, chunk_k=3, min_chunks=2, in_out_degrees=1
    )

    orch = Orchestrator(bus)

    # Оптимизация
    graphview.setViewport(QOpenGLWidget())
    graphview.setOptimizationFlag(
        graphview.OptimizationFlag.DontAdjustForAntialiasing, True
    )

    window = MainApp(
        view=graphview,
    )

    @subscribe_to(bus, "ABSTRACT_COMMAND")
    @register()
    def print_to_window(command: AbstractCommand):
        window.bridge.signal_log.emit(getattr(command, "message", ">"))

    @subscribe_to(bus, "FINAL")
    @register()
    def save(graph: GraphSnapshot):
        c_result = []
        if graph:
            for name, contig in graph.properties["nodes"].items():
                c_result.append(
                    f"@{name.strip('@')}\n{contig['seq']}\n+\n{contig['quality']}"
                )

        c_txt = "\n".join(c_result)

        with open(output_path, "w") as f:
            f.write(c_txt)

    window.show()

    exit = app.exec()

    engine.stop()

    bus.stop()

    sys.exit(exit)


if __name__ == "__main__":
    """Открытие окна"""
    launch()
