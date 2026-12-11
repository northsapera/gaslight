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
База для создания графики.
"""

from __future__ import annotations

import asyncio
import itertools
import threading
import warnings
from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import asdict, dataclass, fields
from types import MappingProxyType
from typing import Any, Literal, cast

from PySide6.QtCore import QPointF, QRectF, QTimer
from PySide6.QtWidgets import (
    QGraphicsItem,
    QGraphicsScene,
    QGraphicsView,
)

__all__ = [
    "ContainerChanges",
    "Draft",
    "RemoteScene",
    "RemoteView",
    "SceneCache",
    "SceneRect",
    "VisualizationContainer",
]


@dataclass(frozen=True)
class Draft(ABC):
    name: str

    @property
    def object_type(self) -> str:
        return self.__class__.__name__

    @property
    @abstractmethod
    def kwargs(self) -> dict[str, Any]:
        pass

    @abstractmethod
    def create(self) -> QGraphicsItem:
        pass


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
class ContainerChanges:
    added: set[str]
    changed: set[str]
    removed: set[str]

    properties: dict[str, dict[str, Any]]
    added_objects: Sequence[Draft]


class VisualizationContainer:
    """Потокобезопасный контейнер-фабрика для передачи состояний объектов."""

    def __init__(self):
        self._state: dict[str, Literal["added", "changed", "removed"]] = {}
        self._added_objects: dict[str, Draft] = {}
        self._properties: dict[str, dict[str, Any]] = {}

        self._lock = threading.Lock()

    # region Команды

    def add_elements(self, elements: Sequence[Draft]):
        with self._lock:
            for d in elements:
                name = d.name

                if not name in self._state:
                    self._state[name] = "added"
                    self._added_objects[name] = d

                else:
                    warnings.warn(
                        f"Do not attempt to add an object `{name}` that already has a recorded state! The object has not been saved."
                    )

    def change_elements(self, elements_properties: dict[str, dict[str, Any]]):
        with self._lock:
            for name, p in elements_properties.items():
                state = self._state.get(name, None)

                if state == "added":
                    warnings.warn(
                        f"Do not attempt to trigger a change to an element immediately after adding it! Wait for it to be rendered first. The properties of object {name} have been discarded."
                    )

                elif state == "changed":
                    self._properties[name].update(p)

                else:
                    self._state[name] = "changed"

                    self._properties[name] = p

    def remove_elements(self, elements: set[str]):
        with self._lock:
            for name in elements:
                if self._state.get(name) == "added":
                    self._state.pop(name, None)

                    self._added_objects.pop(name, None)

                else:
                    self._state[name] = "removed"

                self._properties.pop(name, None)

    async def change_by_steps(
        self,
        elements_properties: Sequence[dict[str, dict[str, Any]]],
        pause: float = 0.1,
    ):
        for prop in elements_properties:
            self.change_elements(prop)
            await asyncio.sleep(pause)

    # endregion Команды

    def get_changes(self) -> ContainerChanges:
        with self._lock:
            added = set()
            changed = set()
            removed = set()

            map_sets = {"added": added, "changed": changed, "removed": removed}

            for k, s in self._state.items():
                map_sets[s].add(k)

            properties = {k: v for k, v in self._properties.items() if k in changed}
            added_objects = list(self._added_objects.values())

            self._state.clear()
            self._properties.clear()
            self._added_objects.clear()

            return ContainerChanges(added, changed, removed, properties, added_objects)


class SceneCache:
    """Потокобезопасный кэш состояния сцены."""

    def __init__(self):
        self._rect: MappingProxyType[
            Literal["left", "right", "top", "bottom", "x", "y", "height", "width"], Any
        ] = MappingProxyType({})
        self._center: tuple[float, float] = (0, 0)
        self._existing_objects: dict[str, MappingProxyType[str, Any]] = {}

        self._lock = threading.Lock()

    def update(self, rect: QRectF, center: QPointF, objects: dict[str, QGraphicsItem]):
        with self._lock:
            self._rect = MappingProxyType(
                {
                    "left": rect.left(),
                    "right": rect.right(),
                    "top": rect.top(),
                    "bottom": rect.bottom(),
                    "x": rect.x(),
                    "y": rect.y(),
                    "height": rect.height(),
                    "width": rect.width(),
                }
            )
            self._center = (center.x(), center.y())

            current_keys = set(objects.keys())
            cached_keys = set(self._existing_objects.keys())

            removed_keys = cached_keys - current_keys
            for k in removed_keys:
                self._existing_objects.pop(k)

            for name, obj in objects.items():
                to_dict = getattr(obj, "to_dict", None)
                new_dict = cast(dict, to_dict()) if callable(to_dict) else {}

                if (
                    name not in self._existing_objects
                    or self._existing_objects[name] != new_dict
                ):
                    self._existing_objects[name] = MappingProxyType(new_dict)

    @property
    def rect(self):
        with self._lock:
            return self._rect

    @property
    def center(self):
        with self._lock:
            return self._center

    @property
    def properties(self) -> MappingProxyType[str, Any]:
        with self._lock:
            return MappingProxyType({"rect": self._rect, "center": self._center})

    def get_object(self, name) -> MappingProxyType[str, Any]:
        with self._lock:
            return self._existing_objects[name]

    @property
    def objects(self) -> MappingProxyType[str, MappingProxyType[str, Any]]:
        with self._lock:
            return MappingProxyType(self._existing_objects)


class RemoteScene(QGraphicsScene):
    def __init__(self, x, y, width, height, cache: SceneCache):
        super().__init__(x, y, width, height)

        self.center_point = QPointF(width // 2, height // 2)

        self.existing_objects = {}

        self.autocounter = itertools.count()

        self.cache = cache
        self.update_cache()

    def update_items(self):
        self.existing_objects = {i.data(0): i for i in self.items()}

    def update_cache(self):
        self.cache.update(self.sceneRect(), self.center_point, self.existing_objects)

    def mousePressEvent(self, event):
        super().mousePressEvent(event)

    def addItem(self, item):
        name = getattr(item, "name", None)
        if name is None:
            name = f"auto_{next(self.autocounter)}"
            item.name = name

        self.update_items()

        if name in self.existing_objects:
            warnings.warn(
                f"Do not attempt to add objects with the same key multiple times! This can lead to memory leaks. Create a different key. The object `{name}` has not been added."
            )
            return

        self.existing_objects.update({name: item})

        super().addItem(item)

        self.update_cache()

    def removeItem(self, item):
        name = getattr(item, "name", None)

        self.update_items()

        if name is None or name not in self.existing_objects:
            warnings.warn(
                f"Do not attempt to delete non-existent objects! The object `{name}` was not removed from the scene."
            )
            return

        self.existing_objects.pop(name)

        super().removeItem(item)

        self.update_cache()

    def get_object(self, name):
        self.update_items()

        return self.existing_objects[name]

    @property
    def objects(self):
        self.update_items()

        return MappingProxyType(self.existing_objects)


class RemoteView(QGraphicsView):
    def __init__(
        self,
        x: float,
        y: float,
        width: float,
        height: float,
        container: VisualizationContainer | None = None,
        parent=None,
        scene_type: type[RemoteScene] = RemoteScene,
        scene_kwargs: dict | None = None,
        animation_time: int = 16,
        cache_time: int = 160,
        items_external_kwargs: dict[type[Draft], dict[str, Any]] | None = None,
    ):
        super().__init__(parent)

        self.container = container

        # Создаем сцену (можно задать начальные границы или оставить дефолтными)
        self.scene_cache = SceneCache()
        self.game_scene = scene_type(
            x,
            y,
            width,
            height,
            self.scene_cache,
            **scene_kwargs if scene_kwargs is not None else {},
        )
        self.setScene(self.game_scene)

        self.items_external_kwargs = (
            items_external_kwargs if items_external_kwargs is not None else {}
        )

        # Таймер (~60 FPS) для анимаций
        self.timer = QTimer(self)
        if self.container is not None:
            self.timer.timeout.connect(self.get_changes)
        self.timer.timeout.connect(self.game_scene.advance)
        self.timer.start(animation_time)

        if self.container is not None:
            # Таймер (~6 FPS) для хэширования
            self.cachetimer = QTimer(self)
            self.cachetimer.timeout.connect(self.game_scene.update_cache)
            self.cachetimer.start(cache_time)

    def get_changes(self):
        if self.container is not None:
            changes = self.container.get_changes()

            for d in changes.added_objects:
                external_kwargs = self.items_external_kwargs.get(type(d), {})
                element = d.create(**external_kwargs)
                self.add_item(element)

            try:
                for name in changes.changed:
                    item = self.game_scene.get_object(name)

                    properties = changes.properties[name]

                    self.set_item_target(item, properties)

                for name in changes.removed:
                    item = self.game_scene.get_object(name)

                    self.kill_item(item)

            except KeyError as e:
                warnings.warn(
                    f"Do not attempt to modify an object {e} that does not exist in the scene! Changes rejected."
                )

    def add_item(self, item):
        self.game_scene.addItem(item)

    def kill_item(self, item):
        if hasattr(item, "kill"):
            item.kill()
        else:
            self.game_scene.removeItem(item)

    def set_item_target(self, item, kwargs: dict):
        if hasattr(item, "target_map"):
            for k, v in kwargs.items():
                item.target_map[k](**{k: v})
        else:
            warnings.warn(f"Item {item} doesn't have 'target_map' attr!")


@dataclass
class SceneRect:
    x: int
    y: int
    width: int
    height: int
