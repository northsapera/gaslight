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

"""Специализированные классы для корректной настройки работы сборщика на втором ядре."""

import multiprocessing
import warnings
from typing import Literal

from src.assembler.engine.gaslight import *

__all__ = [
    "EngineInput",
    "EngineOutput",
    "GAsLightDispatcher",
    "GAsLightDriver",
    "GAsLightTranslator",
]

EngineInputSignals = ["NEXT", "_actualize", "__END__"]
EngineInput = Literal["NEXT", "_actualize", "__END__"]
EngineOutput = Literal["STOP"]


class GAsLightDriver:
    def __init__(
        self,
        in_queue: multiprocessing.Queue,
    ):
        self.in_queue = in_queue

    def signal(self, signal: EngineInput):
        self.in_queue.put(signal, timeout=10)


class GAsLightDispatcher:
    def __init__(
        self,
        in_queue: multiprocessing.Queue,
        out_queue: multiprocessing.Queue,
        config: AssemblerConfig,
    ):
        self.in_queue = in_queue
        self.out_queue = out_queue

        self.engine = GenomeAssemblyEngine(config)

    def run(self):
        avalaible = True
        while avalaible:
            signal: EngineInput = self.in_queue.get()

            response = None

            if signal == "NEXT":
                try:
                    response = next(self.engine.session)
                except StopIteration:
                    avalaible = False
                    response = "STOP"

            elif signal == "_actualize":
                response = self.engine.get_actual_graph()

            elif signal == "__END__":
                response = "__END__"

            else:
                warnings.warn(
                    f"Unknown input signal name `{signal}`! Available signals: {EngineInputSignals}"
                )

            if response is not None:
                self.out_queue.put(response, timeout=10)


class GAsLightTranslator:
    def __init__(
        self,
        out_queue: multiprocessing.Queue,
    ):
        self.out_queue = out_queue

    def run(self):
        response: EngineOutput | AssemblerResponse = self.out_queue.get()

        return response
