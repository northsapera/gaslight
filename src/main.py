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

import sys

from PySide6.QtWidgets import (
    QApplication,
)
from smarteventbus import (
    bus,
)

from src.assembler import *
from src.core.abstract_commands import *
from src.core.graphsnapshot import *
from src.orchestrator import Orchestrator
from src.ui import *


def main():
    bus.start()
    app = QApplication(sys.argv)

    orch = Orchestrator(bus)

    graphrect = SceneRect(0, 0, 2000, 2000)
    overlaprect = SceneRect(-24, -24, 5000, 500)

    orch.open(graphrect, overlaprect, 24, 32)

    exit = app.exec()
    if orch.engine is not None:
        orch.engine.stop()
    bus.stop()
    sys.exit(exit)
