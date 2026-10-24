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

import math
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, fields
from typing import Literal, TypedDict

from src.core.config import GraphShape
from src.utils.hexchanger import argb, modify_hex_color

# region Базовые конфигурации

NodeShape = Literal["o", "s"]

StatusTypes = Literal["node", "edge", "read", "contig", "standartedge", "microloading"]

# endregion Базовые конфигурации


# region Настройки отрисовки объектов


@dataclass(frozen=True)
class ObjectVisual(ABC):
    """Базовый класс для настроек отрисовки объектов."""

    def to_dict(self) -> dict:
        """Превращает датакласс в словарь, игнорируя поля, начинающиеся с '_'."""

        return {k: v for k, v in asdict(self).items() if not k.startswith("_")}

    @classmethod
    @abstractmethod
    def create_visual(
        cls,
        *args,
        **kwargs,
    ) -> ObjectVisual:
        return cls(*args, **kwargs)


@dataclass(frozen=True)
class NodeVisual(ObjectVisual):
    color: str = argb("#000000FF")
    easing_factor: float = 0.1
    radius: int = 15
    node_shape: NodeShape = "o"
    line_color: str = argb("#2C1A36")
    line_weight: int = 1
    hint: str = "Нод"
    text_color: str = argb("#FFFFFFFF")
    font: tuple | None = ("Courier New", 8, 100)
    text_lod: float = 0.6
    text_min_radius: int = 8

    status: StatusTypes = "node"

    _max_seq_len = 50
    _area_merges_delta: int = 1000

    @classmethod
    def create_visual(
        cls,
        seq: str = "",
        quality: str = "",
        length: int = 0,
        merges: int = 0,
        status: StatusTypes = "node",
        name: str | None = None,
        *args,
        **kwargs,
    ) -> NodeVisual:

        seq_text = (
            seq
            if len(seq) <= cls._max_seq_len
            else f"{seq[: (cls._max_seq_len - 4) // 2]}....{seq[-((cls._max_seq_len - 4) // 2) - 1 :]}"
        )
        quality_text = (
            quality
            if len(quality) <= cls._max_seq_len
            else f"{quality[: (cls._max_seq_len - 4) // 2]}....{quality[-((cls._max_seq_len - 4) // 2) - 1 :]}"
        )

        name_txt = f"Name:{name}\n" if name is not None else ""
        hint = f"{name_txt}Type: {status}\nMerges count: {merges}\nSequence: {seq_text}\nQuality:  {quality_text}\nLength: {length}"

        radius = round(
            math.sqrt(cls.radius**2 + (merges * cls._area_merges_delta) / math.pi)
        )

        line_color = modify_hex_color(
            cls.line_color, dr=merges * 66, dg=-merges * 66, db=-merges * 66
        )

        return cls(hint=hint, radius=radius, line_color=line_color)


@dataclass(frozen=True)
class EdgeVisual(ObjectVisual):
    weight: int = 4
    arrow_mult: float = 4
    color: str = argb("#4B4B4B")
    easing_factor: float = 0.1

    status: StatusTypes = "edge"

    _weigth_to_line: float = 33

    @classmethod
    def create_visual(cls, weight: int = 13, *args, **kwargs) -> EdgeVisual:
        line_weight = max(round(weight / cls._weigth_to_line), cls.weight)
        line_color = modify_hex_color(
            cls.color, dr=weight * 2, dg=-weight * 2, db=-weight * 2
        )
        return cls(weight=line_weight, color=line_color)


@dataclass(frozen=True)
class ReadNodeVisual(NodeVisual):  # Используется через распаковку
    color: str = argb("#2B9C9C5E")
    easing_factor: float = 0.1
    node_shape: NodeShape = "o"
    line_color: str = argb("#00C3CA")
    line_weight: int = 1
    hint: str = "Рид"
    font: tuple | None = ("Courier New", 8, 1000)
    text_lod: float = 0.6
    text_min_radius: int = 8
    status: StatusTypes = "read"


@dataclass(frozen=True)
class MergedNodeVisual(NodeVisual):  # Используется через распаковку
    color: str = argb("#0C7E4578")
    easing_factor: float = 0.1
    node_shape: NodeShape = "o"
    line_color: str = argb("#00FF73")
    line_weight: int = 1
    hint: str = "Контиг"
    font: tuple | None = ("Courier New", 14, 1000)
    text_lod: float = 0.4
    text_min_radius: int = 14
    status: StatusTypes = "contig"


@dataclass(frozen=True)
class StandartEdgeVisual(EdgeVisual):  # Используется через распаковку
    weight: int = 4
    arrow_mult: float = 4
    color: str = argb("#388561")
    easing_factor: float = 0.1
    status: StatusTypes = "standartedge"


@dataclass(frozen=True)
class MicroloadingVisual(ObjectVisual):  # Используется через распаковку
    color: str = argb("#86FBFF4E")
    line_color: str = argb("#03009CCE")
    hint: str = ""
    radius: int = 25
    text_min_radius: int = 1000
    easing_factor: float = 0.3
    status: StatusTypes = "microloading"

    @classmethod
    def create_visual(
        cls,
        *args,
        **kwargs,
    ) -> ObjectVisual:
        return cls(*args, **kwargs)


visual_map: dict[str, type[ObjectVisual]] = {
    "node": NodeVisual,
    "read": ReadNodeVisual,
    "contig": MergedNodeVisual,
    "microloading": MicroloadingVisual,
    "edge": EdgeVisual,
    "standartedge": StandartEdgeVisual,
}

# endregion Настройки отрисовки объектов


# region Настройки распределения нод


@dataclass(frozen=True)
class LayoutSettings(ABC):
    """Базовый класс для настроек распределения нод на сцене"""

    def to_dict(self) -> dict:
        """Превращает датакласс в словарь, игнорируя поля, начинающиеся с '_'."""

        return {k: v for k, v in asdict(self).items() if not k.startswith("_")}


@dataclass(frozen=True)
class SpringLayoutSettings(LayoutSettings):  # Используется через распаковку
    center: tuple[float, float] = (0, 0)
    k: float | None = None  # Оптимальное расстояние между узлами
    iterations: int = 10  # Количество итераций симуляции
    threshold: float = 0.0001  # Порог сходимости
    weight: str | None = "weight"  # Название атрибута веса ребра
    scale: float = 500.0  # Масштаб позиции (размер области)
    seed: int | None = None  # Фиксация генератора случайных чисел


@dataclass(frozen=True)
class CircularLayoutSettings(LayoutSettings):  # Используется через распаковку
    center: tuple[float, float] = (0, 0)
    scale: float = 500.0  # Масштаб размещения по кругу


@dataclass(frozen=True)
class KamadaKawaiLayoutSettings(LayoutSettings):  # Используется через распаковку
    center: tuple[float, float] = (0, 0)
    weight: str | None = "weight"  # Атрибут веса ребра
    scale: float = 500.0  # Масштаб области


@dataclass(frozen=True)
class ShellLayoutSettings(LayoutSettings):  # Используется через распаковку
    center: tuple[float, float] = (0, 0)
    scale: float = 500.0  # Масштаб области


@dataclass(frozen=True)
class SpectralLayoutSettings(LayoutSettings):  # Используется через распаковку
    center: tuple[float, float] = (0, 0)
    weight: str | None = "weight"  # Атрибут веса ребра
    scale: float = 500.0  # Масштаб области


@dataclass(frozen=True)
class RandomLayoutSettings(LayoutSettings):  # Используется через распаковку
    center: tuple[float, float] = (0, 0)
    scale: float = 500.0
    seed: int | None = None  # Фиксация случайных координат


@dataclass(frozen=True)
class CircleLayoutSettings(LayoutSettings):  # Используется через распаковку
    center: tuple[float, float] = (0, 0)
    radius: int = 250  # Радиус круга
    n: int = 1080  # Количество вершин


class LayoutSettingsMap(TypedDict):
    spring: type[SpringLayoutSettings]
    circular: type[CircularLayoutSettings]
    kamada_kawai: type[KamadaKawaiLayoutSettings]
    shell: type[ShellLayoutSettings]
    spectral: type[SpectralLayoutSettings]
    random: type[RandomLayoutSettings]
    circle: type[CircleLayoutSettings]


layout_settings: LayoutSettingsMap = {
    "spring": SpringLayoutSettings,
    "circular": CircularLayoutSettings,
    "kamada_kawai": KamadaKawaiLayoutSettings,
    "shell": ShellLayoutSettings,
    "spectral": SpectralLayoutSettings,
    "random": RandomLayoutSettings,
    "circle": CircleLayoutSettings,
}


def create_layout_settings(shape: GraphShape, **attr):
    l = layout_settings[shape]

    valid_fields = {f.name for f in fields(l)}
    attr_to_use = {k: v for k, v in attr.items() if k in valid_fields}

    return l(**attr_to_use)


# endregion Настройки распределения нод
