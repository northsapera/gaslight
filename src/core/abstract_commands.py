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

from abc import ABC
from dataclasses import dataclass, field
from enum import Enum

from src.core.config import GraphShape
from src.core.graphsnapshot import GraphSnapshot
from src.core.threadsafeconter import ThreadSafeCounter

__all__ = [
    "ACT",
    "AbstractCommand",
    "AbstractCommandType",
    "AlignmentCommand",
    "ExtraCommand",
    "Final",
    "InitGraphCommand",
    "InitReadCommand",
    "MergeNodesCommand",
    "PosZoom",
    "RefreshGraphCommand",
    "TakeGraphWayCommand",
    "TrimGraphCommand",
    "create_command",
]


command_counter = ThreadSafeCounter()


@dataclass
class Command(ABC):
    """Базовый класс для всех команд"""

    id: int = field(default_factory=command_counter, init=False)

    def to_dict(self) -> dict:
        result = {k: v for k, v in self.__dict__.items()}
        result.pop("id")
        return result


@dataclass
class AbstractCommand(Command, ABC):
    """Базовый класс для всех абстрактных команд графа"""


@dataclass
class InitReadCommand(AbstractCommand):
    graph: GraphSnapshot
    new_read: str

    message: str = ">>> Граф инициализируется..."


@dataclass
class InitGraphCommand(AbstractCommand):
    graph: GraphSnapshot
    shape: GraphShape

    message: str = ">>> Граф инициализирован"


@dataclass
class TrimGraphCommand(AbstractCommand):
    graph: GraphSnapshot

    message: str = "> Чистка графа"


@dataclass
class RefreshGraphCommand(AbstractCommand):
    shape: GraphShape
    graph: GraphSnapshot | None

    message: str = "> Граф обновлен"


@dataclass
class MergeNodesCommand(AbstractCommand):
    nodes: dict[str, tuple[list[str], dict]]
    edges: dict[str, list[tuple[str, str, dict]]]

    message: str = "> Слияние нод"


@dataclass
class TakeGraphWayCommand(AbstractCommand):
    edges: list[str]

    message: str = "> Прокладывание пути"


@dataclass
class AlignmentCommand(AbstractCommand):
    anchores_reads: dict[str, int]

    message: str = "> Выравнивание"


@dataclass
class Final(AbstractCommand):
    shape: GraphShape = "circle"
    graph: GraphSnapshot | None = None

    message: str = ">>> Слияние завершено!"


class AbstractCommandType(Enum):
    """Энум для идентификации типов команд и хранения ссылки на класс"""

    INIT_READ = InitReadCommand  # Инициализация графа
    INIT_GRAPH = InitGraphCommand  # Инициализация графа
    TRIM = TrimGraphCommand  # Чистка от пузырей и т.д.
    REFRESH = RefreshGraphCommand  # Распределение точек
    MERGE = MergeNodesCommand  # Слияние точек
    TAKE_WAY = TakeGraphWayCommand  # Прокладывание пути
    ALIGNMENT = AlignmentCommand  # Выравнивание ридов
    FINAL = Final  # Конец слияния


@dataclass
class ExtraCommand(Command, ABC):
    """Команды, дающие дополнительные возможности и требующие сложной транскрипции, например, масштабирование.
    Предполагается ручной запуск.
    """


@dataclass
class PosZoom(ExtraCommand):
    zoom: float


class ExtraCommandType(Enum):
    """Энум для идентификации типов команд и хранения ссылки на класс"""

    POSZOOM = PosZoom  # Масштабирование с сохранением размеров


def create_command(cmd_type: AbstractCommandType, **kwargs) -> AbstractCommand:
    command_cls: type[AbstractCommand] = cmd_type.value
    return command_cls(**kwargs)


ACT = AbstractCommandType
