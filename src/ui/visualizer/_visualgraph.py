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
Специализированный графический движок для отрисовки графов.
Поддерживает отрисовку узлов Node и ребер Edge. Объекты самоанимирующиеся.
Управление движком строится на декларативном подходе через специазированный контейнер VisualizationContainer.
Контейнер потокобезопасный. Команды:
- add_elements: принимает множество элементов (Node | Edge), добавляет на сцену (анимированно).
- change_elements: принимает словарь {имя элемента: словарь свойств}, запускает анимации изменения.
  При повторном добавлении до отрисовки накапивает изменения.
- remove_elements: принимает множество имен элементов, убивает.

> Важно: добавляемые элементы должны иметь атрибут `name`. Он должен быть уникальным для каждого элемента.
"""

from __future__ import annotations

import math
import warnings
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, cast

from PySide6.QtCore import QLineF, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPen, QPolygonF
from PySide6.QtWidgets import (
    QGraphicsItem,
    QGraphicsLineItem,
    QGraphicsView,
    QStyleOptionGraphicsItem,
)

from src.ui.core.customqgraphics import *
from src.ui.visualizer.visualizer_config import NodeShape, StatusTypes

__all__ = [
    "EdgeDraft",
    "ExtraFigureDraft",
    "GraphScene",
    "GraphView",
    "NodeDraft",
]


@dataclass(frozen=True)
class NodeDraft(Draft):
    x: float
    y: float
    color: QColor | str = "#0793AC"
    line_color: QColor | str = "#000000"
    line_weight: int = 1
    hint: str = "Нод"
    easing_factor: float = 0.1
    radius: int = 15
    node_shape: NodeShape = "o"
    text_color: QColor | str = "#FFFFFF"
    font: (
        QFont
        | tuple[str, int]
        | tuple[str, int, int]
        | tuple[str, int, int, bool]
        | None
    ) = None
    text_lod: float = 0.6
    text_min_radius: int = 8

    status: StatusTypes = "node"

    @property
    def kwargs(self) -> dict[str, Any]:
        # Возвращаем всё, кроме name
        return {
            "x": self.x,
            "y": self.y,
            "color": self.color,
            "line_color": self.line_color,
            "line_weight": self.line_weight,
            "hint": self.hint,
            "easing_factor": self.easing_factor,
            "radius": self.radius,
            "node_shape": self.node_shape,
            "text_color": self.text_color,
            "font": self.font,
            "text_lod": self.text_lod,
            "text_min_radius": self.text_min_radius,
        }

    def create(self) -> Node:
        return Node(name=self.name, **self.kwargs)


@dataclass(frozen=True)
class EdgeDraft(Draft):
    source_node_name: str
    target_node_name: str
    weight: float = 2
    arrow_mult: float = 4
    color: QColor | str = "gray"
    style: Qt.PenStyle = Qt.PenStyle.SolidLine
    easing_factor: float = 0.1

    status: StatusTypes = "edge"

    @property
    def kwargs(self) -> dict[str, Any]:
        return {
            "source_node_name": self.source_node_name,
            "target_node_name": self.target_node_name,
            "weight": self.weight,
            "arrow_mult": self.arrow_mult,
            "color": self.color,
            "style": self.style,
            "easing_factor": self.easing_factor,
        }

    def create(self) -> Edge:
        return Edge(name=self.name, **self.kwargs)


@dataclass(frozen=True)
class ExtraFigureDraft(Draft):
    x: float
    y: float
    color: QColor | str = "#0793AC"
    line_color: QColor | str = "#000000"
    line_weight: int = 1
    hint: str = "Нод"
    easing_factor: float = 0.1
    radius: int = 15
    node_shape: NodeShape = "o"
    text_color: QColor | str = "#FFFFFF"
    font: (
        QFont
        | tuple[str, int]
        | tuple[str, int, int]
        | tuple[str, int, int, bool]
        | None
    ) = None
    text_lod: float = 0.6
    text_min_radius: int = 8

    @property
    def kwargs(self) -> dict[str, Any]:
        # Возвращаем всё, кроме name
        return {
            "x": self.x,
            "y": self.y,
            "color": self.color,
            "line_color": self.line_color,
            "line_weight": self.line_weight,
            "hint": self.hint,
            "easing_factor": self.easing_factor,
            "radius": self.radius,
            "node_shape": self.node_shape,
            "text_color": self.text_color,
            "font": self.font,
            "text_lod": self.text_lod,
            "text_min_radius": self.text_min_radius,
        }

    def create(self) -> Node:
        return Node(name=self.name, **self.kwargs)


class Node(QGraphicsItem):
    """Кастомный нод с настроенными анимациями через метод advance."""

    def __init__(
        self,
        name: str,
        x: float,
        y: float,
        color: QColor | str,
        line_color: QColor | str = "#000000",
        line_weight: int = 1,
        hint: str = "Нод",
        easing_factor: float = 0.1,
        radius: int = 15,
        node_shape: NodeShape = "o",
        text_color: QColor | str = "#FFFFFF",
        font: QFont
        | tuple[str, int]
        | tuple[str, int, int]
        | tuple[str, int, int, bool]
        | None = None,
        text_lod: float = 0.6,
        text_min_radius: int = 8,
        status: StatusTypes = "node",
    ):
        super().__init__()
        self.setData(0, name)

        self.setPos(x, y)

        self.name = name
        self.hint = hint
        self.setToolTip(self.hint)

        self.target_pos: QPointF = self.scenePos()
        self.easing_factor = easing_factor

        self.dx = 0
        self.dy = 0

        self.color = color if isinstance(color, QColor) else QColor(color)
        self.target_color = self.color

        self.line_color = (
            line_color if isinstance(line_color, QColor) else QColor(line_color)
        )
        self.line_weight = line_weight

        self.radius = 0
        self.target_radius = radius

        self.is_dragging = False
        self.alive = True

        self.node_shape = node_shape

        self.text_color = (
            text_color if isinstance(text_color, QColor) else QColor(text_color)
        )
        if isinstance(font, tuple):
            self.font = QFont(*font)
        elif isinstance(font, QFont):
            self.font = font
        else:
            self.font = QFont("Arial", 8)
        self.text_lod = text_lod
        self.text_min_radius = text_min_radius

        self.status = status

    @property
    def object_type(self) -> str:
        return self.__class__.__name__

    def to_dict(self):
        return {
            # Основные данные и текст
            "name": self.name,
            "hint": self.hint,
            "node_shape": self.node_shape,
            "status": self.status,
            "object_type": self.object_type,
            # Позиционирование и геометрия
            "pos": (self.scenePos().x(), self.scenePos().y()),
            "target_pos": (self.target_pos.x(), self.target_pos.y()),
            "radius": self.radius,
            "target_radius": self.target_radius,
            "dx": self.dx,
            "dy": self.dy,
            # Анимация и состояние
            "easing_factor": self.easing_factor,
            "is_dragging": self.is_dragging,
            "alive": self.alive,
            # Цвета (конвертируем QColor в HEX-строку, например "#ff0000")
            "color": self.color.name(),
            "target_color": self.target_color.name(),
            "line_color": self.line_color.name(),
            "line_weight": self.line_weight,
            # Текст и шрифт
            "text_color": self.text_color.name(),
            "font": {
                "family": self.font.family(),
                "pointSize": self.font.pointSize(),
                "bold": self.font.bold(),
                "italic": self.font.italic(),
            },
            "text_lod": self.text_lod,
            "text_min_radius": self.text_min_radius,
        }

    # region Обязательные методы

    def boundingRect(self) -> QRectF:
        base_rect = QRectF(-self.radius, -self.radius, self.radius * 2, self.radius * 2)

        if self.radius <= self.text_min_radius or not self.name:
            return base_rect

        font_metrics = QFontMetrics(self.font)
        text_width = font_metrics.horizontalAdvance(self.name)
        text_height = font_metrics.height()

        text_rect = QRectF(-text_width / 2, -text_height / 2, text_width, text_height)
        return base_rect.united(text_rect)

    def paint(self, painter, option, widget=None):
        """Логика отрисовки айтема."""
        lod = QStyleOptionGraphicsItem.levelOfDetailFromTransform(
            painter.worldTransform()
        )

        pen = QPen(QColor(self.line_color))
        pen.setWidth(self.line_weight)
        painter.setPen(pen)
        painter.setBrush(self.color)

        if self.node_shape == "o":
            painter.drawEllipse(
                -self.radius, -self.radius, self.radius * 2, self.radius * 2
            )
        elif self.node_shape == "s":
            painter.drawRect(
                -self.radius, -self.radius, self.radius * 2, self.radius * 2
            )
        else:
            raise RuntimeError("Wrong shape type str!")

        if self.radius > self.text_min_radius and lod > self.text_lod:
            painter.setPen(self.text_color)
            painter.setFont(self.font)
            painter.drawText(
                QRectF(-self.radius, -self.radius, self.radius * 2, self.radius * 2),
                Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextDontClip,
                self.name,
            )

    # endregion Обязательные методы

    # region Методы анимации

    def _shifting(self):
        self_pos = self.scenePos()

        diff_x = self.target_pos.x() - self_pos.x()
        diff_y = self.target_pos.y() - self_pos.y()

        if not diff_x and not diff_y:
            return

        if abs(diff_x) < 0.2 and abs(diff_y) < 0.2:
            self.setPos(self.target_pos)
            self.dx = 0
            self.dy = 0
            return

        self.dx = diff_x * self.easing_factor
        self.dy = diff_y * self.easing_factor

        self.moveBy(self.dx, self.dy)

    def _change_radius(self):
        diff_r = self.target_radius - self.radius

        if not diff_r:
            return

        self.prepareGeometryChange()

        if abs(diff_r) < 0.2:
            self.radius = self.target_radius
        else:
            self.radius += diff_r * self.easing_factor

        self.update()

    def _change_color(self):
        if self.color == self.target_color:
            return

        cur_r = self.color.redF()
        cur_g = self.color.greenF()
        cur_b = self.color.blueF()
        cur_a = self.color.alphaF()

        tgt_r = self.target_color.redF()
        tgt_g = self.target_color.greenF()
        tgt_b = self.target_color.blueF()
        tgt_a = self.target_color.alphaF()

        diff_r = tgt_r - cur_r
        diff_g = tgt_g - cur_g
        diff_b = tgt_b - cur_b
        diff_a = tgt_a - cur_a

        if (
            abs(diff_r) < 0.01
            and abs(diff_g) < 0.01
            and abs(diff_b) < 0.01
            and abs(diff_a) < 0.01
        ):
            self.color = self.target_color
            self.update()
            return

        new_r = cur_r + diff_r * self.easing_factor
        new_g = cur_g + diff_g * self.easing_factor
        new_b = cur_b + diff_b * self.easing_factor
        new_a = cur_a + diff_a * self.easing_factor

        self.color.setRgbF(new_r, new_g, new_b, new_a)
        self.update()

    def _prepare(self):
        pass

    def _check_living(self):
        if not self.alive:
            if self.radius != 0 and self.target_radius != 0:
                self.target_radius = 0

            elif self.radius == 0:
                scene = self.scene()
                if scene is not None:
                    scene.removeItem(self)

    def advance(self, phase):
        """
        Вызывается сценой дважды за тик (phase == 0 перед шагом, phase == 1 сам шаг).
        Здесь описывается вся физика/анимация конкретного объекта.
        """
        if phase == 0:
            self._prepare()
            return

        self._shifting()
        self._change_radius()
        self._change_color()
        self._check_living()

    # endregion Методы анимации

    # region Методы целеполагания

    def set_target_pos(self, point: QPointF | tuple[float, float]):
        if isinstance(point, QPointF):
            self.target_pos = point
        else:
            self.target_pos = QPointF(*point)

    def set_target_radius(self, radius: int):
        self.target_radius = radius

    def set_target_color(self, color: QColor | str):
        if isinstance(color, str):
            self.target_color = QColor(color)
        else:
            self.target_color = color

    def kill(self):
        self.alive = False

    @property
    def target_map(self):
        return {
            "point": self.set_target_pos,
            "radius": self.set_target_radius,
            "color": self.set_target_color,
        }

    # endregion Методы целеполагания

    # region Методы для перетаскивания мышкой

    def mousePressEvent(self, event):
        """Срабатывает при клике левой кнопкой мыши по шарику"""
        if event.button() == Qt.MouseButton.LeftButton:
            self.is_dragging = True
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        """Срабатывает при перемещении мыши с зажатой кнопкой"""
        if self.is_dragging:
            self.target_pos = event.scenePos()

            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        """Срабатывает при отпускании кнопки мыши"""
        if event.button() == Qt.MouseButton.LeftButton and self.is_dragging:
            self.is_dragging = False
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    # endregion Методы для перетаскивания мышкой


class Edge(QGraphicsLineItem):
    """Ребро графа, автоматически следующее за позициями двух нод."""

    def __init__(
        self,
        name: str,
        source_node_name: str,
        target_node_name: str,
        weight: float = 2,
        arrow_mult: float = 4,
        color: QColor | str = "gray",
        style: Qt.PenStyle = Qt.PenStyle.SolidLine,
        easing_factor: float = 0.1,
        status: StatusTypes = "edge",
    ):
        super().__init__()
        self.setData(0, name)

        self.name = name

        self.source_node_name = source_node_name
        self.target_node_name = target_node_name

        self.source_node: Node | None = None
        self.target_node: Node | None = None

        self.color = color if isinstance(color, QColor) else QColor(color)
        self.target_color = self.color

        self.weight = 0
        self.target_weight = weight
        self.arrow_mult = arrow_mult
        self.arrow_weight = self.weight * self.arrow_mult

        self.style = style

        self.easing_factor = easing_factor

        self.prev_p1 = None
        self.prev_p2 = None
        self.prev_weight = None

        self.alive = True

        self.distance: float = -1

        self.setZValue(-1)

        self.status = status

    @property
    def object_type(self) -> str:
        return self.__class__.__name__

    def to_dict(self):
        return {
            # Идентификаторы и связи
            "source_node_name": self.source_node_name,
            "target_node_name": self.target_node_name,
            "status": self.status,
            "object_type": self.object_type,
            # Вес и геометрия
            "weight": self.weight,
            "target_weight": self.target_weight,
            "arrow_mult": self.arrow_mult,
            "arrow_weight": self.arrow_weight,
            "distance": self.distance,
            # Стили и анимация
            "style": self.style,
            "easing_factor": self.easing_factor,
            "alive": self.alive,
            # Цвета (конвертируем QColor в HEX-строку)
            "color": self.color.name(),
            "target_color": self.target_color.name(),
            # Кэшированные точки (если они есть, конвертируем в кортежи из координат)
            "prev_p1": (
                (self.prev_p1.x(), self.prev_p1.y())
                if self.prev_p1 is not None
                else None
            ),
            "prev_p2": (
                (self.prev_p2.x(), self.prev_p2.y())
                if self.prev_p2 is not None
                else None
            ),
            "prev_weight": self.prev_weight,
        }

    # region Обязательные методы

    def boundingRect(self):
        """Расширяем boundingRect ребра с учетом стрелки и толщины пера,
        чтобы Qt корректно очищал область при перерисовке.
        """
        extra = max(self.arrow_weight, 30)
        line = self.line()

        rect = QRectF(line.p1(), line.p2()).normalized()
        return rect.adjusted(-extra, -extra, extra, extra)

    def paint(self, painter, option, widget=None):
        """Отрисовка линии ребра + треугольной стрелки на конце."""

        if (
            self.scene is None or self.source_node is None or self.target_node is None
        ) or (
            self.distance < self.source_node.radius + self.target_node.radius
        ):  # Если длина менее расстояния между нодами
            return

        self.setPen(QPen(self.color, self.weight, self.style))

        super().paint(painter, option, widget)

        line = self.line()
        p1 = line.p1()
        p2 = line.p2()

        angle = math.atan2(p2.y() - p1.y(), p2.x() - p1.x())
        arrow_size = self.arrow_weight

        arrow_p0 = p2 + QPointF(
            math.cos(angle) * arrow_size,
            math.sin(angle) * arrow_size,
        )
        arrow_p1 = p2 - QPointF(
            math.cos(angle - math.pi / 6) * arrow_size,
            math.sin(angle - math.pi / 6) * arrow_size,
        )
        arrow_p2 = p2 - QPointF(
            math.cos(angle + math.pi / 6) * arrow_size,
            math.sin(angle + math.pi / 6) * arrow_size,
        )

        arrow_head = QPolygonF([arrow_p0, arrow_p1, arrow_p2])

        painter.setBrush(self.color)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPolygon(arrow_head)

    # endregion Обязательные методы

    # region Методы анимации

    def _update_position(self):
        """Пересчитывает координаты линии с учетом радиусов нод (чтобы стрелка была снаружи)."""
        if self.scene is None or self.source_node is None or self.target_node is None:
            return

        p1 = self.source_node.scenePos()
        p2 = self.target_node.scenePos()

        if (p1 == self.prev_p1 and p2 == self.prev_p2) and (
            self.prev_weight == self.weight
        ):
            return

        self.prev_p1 = p1
        self.prev_p2 = p2

        diff_x = p2.x() - p1.x()
        diff_y = p2.y() - p1.y()

        if not diff_x and not diff_y:
            return

        self.prepareGeometryChange()

        self.distance = math.hypot(diff_x, diff_y)

        if self.distance > 0:
            ux = diff_x / self.distance
            uy = diff_y / self.distance

            r2 = self.target_node.radius

            start_p = p1
            end_p = QPointF(
                p2.x() - ux * (r2 + self.arrow_weight),
                p2.y() - uy * (r2 + self.arrow_weight),
            )

            self.setLine(QLineF(start_p, end_p))
        else:
            self.setLine(QLineF(p1, p2))

    def _change_weight(self):
        diff_w = self.target_weight - self.weight

        if not diff_w:
            return

        self.prepareGeometryChange()

        if abs(diff_w) < 0.2:
            self.weight = self.target_weight
        else:
            self.weight += diff_w * self.easing_factor

        self.arrow_weight = self.weight * self.arrow_mult

        self.update()

    def _change_color(self):
        if self.color == self.target_color:
            return

        cur_r = self.color.redF()
        cur_g = self.color.greenF()
        cur_b = self.color.blueF()
        cur_a = self.color.alphaF()

        tgt_r = self.target_color.redF()
        tgt_g = self.target_color.greenF()
        tgt_b = self.target_color.blueF()
        tgt_a = self.target_color.alphaF()

        diff_r = tgt_r - cur_r
        diff_g = tgt_g - cur_g
        diff_b = tgt_b - cur_b
        diff_a = tgt_a - cur_a

        if (
            abs(diff_r) < 0.01
            and abs(diff_g) < 0.01
            and abs(diff_b) < 0.01
            and abs(diff_a) < 0.01
        ):
            self.color = self.target_color
            self.update()
            return

        new_r = cur_r + diff_r * self.easing_factor
        new_g = cur_g + diff_g * self.easing_factor
        new_b = cur_b + diff_b * self.easing_factor
        new_a = cur_a + diff_a * self.easing_factor

        self.color.setRgbF(new_r, new_g, new_b, new_a)
        self.update()

    def _prepare(self):
        scene = cast(GraphScene, self.scene())
        if scene is None:
            return

        objects: MappingProxyType[str, QGraphicsItem] = scene.objects

        found_source = cast(Node, objects.get(self.source_node_name))
        found_target = cast(Node, objects.get(self.target_node_name))

        # Если ноды еще не были привязаны (инициализация)
        if self.source_node is None or self.target_node is None:
            self.source_node = found_source
            self.target_node = found_target
            return

        # Если ноды были привязаны, но на сцене подсунули другие объекты
        if self.source_node is not found_source or self.target_node is not found_target:
            warnings.warn(
                f"A discrepancy has been detected between the anchor nodes and the rendered elements for the edge {self.name}! The nodes have been redefined."
            )
            self.source_node = found_source
            self.target_node = found_target
            return

        # Если ноды привязаны, существуют, но умирают
        no_anchor = not getattr(self.source_node, "alive", False) or not getattr(
            self.target_node, "alive", False
        )
        if no_anchor:
            self.alive = False

    def _check_living(self):
        if not self.alive:
            if self.weight != 0 and self.target_weight != 0:
                self.target_weight = 0

            elif self.weight == 0:
                scene = self.scene()
                if scene is not None:
                    scene.removeItem(self)

    def advance(self, phase):
        """
        Сцена вызывает advance у всех элементов автоматически.
        В фазе 1 (сам шаг анимации) обновляем положение линии,
        если одна из нод сдвинулась (прилетела на новое место или перетаскивается мышкой).
        """
        if phase == 0:
            self._prepare()
            return

        self._update_position()
        self._change_weight()
        self._change_color()
        self._check_living()

    # endregion Методы анимации

    # region Методы целеполагания

    def set_nodes(self, nodes: tuple[str | None, str | None]):
        in_node = nodes[0] if nodes[0] is not None else self.source_node_name
        out_node = nodes[1] if nodes[1] is not None else self.source_node_name

        self.source_node_name = in_node
        self.target_node_name = out_node

    def set_target_weight(self, weight: float):
        self.target_weight = weight

    def set_target_color(self, color: QColor | str):
        self.target_color = color if isinstance(color, QColor) else QColor(color)

    def kill(self):
        self.alive = False

    @property
    def target_map(self):
        return {
            "nodes": self.set_nodes,
            "weight": self.set_target_weight,
            "color": self.set_target_color,
        }

    # endregion Методы целеполагания


class GraphScene(RemoteScene):
    def __init__(self, x, y, width, height, cache: SceneCache):
        super().__init__(x, y, width, height, cache)


class GraphView(RemoteView):
    def __init__(
        self,
        x: float,
        y: float,
        width: float,
        height: float,
        container: VisualizationContainer | None = None,
        parent=None,
    ):
        super().__init__(x, y, width, height, container, parent, scene_type=GraphScene)

        # Отключаем скроллбары для чистоты интерфейса
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        # ВАЖНО: зум и скейл относительно курсора
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)

        # Переменные для перетаскивания сцены правой кнопкой мыши
        self._is_panning = False
        self._pan_start_pos = QPointF()

    def wheelEvent(self, event):
        """Масштабирование (зум) колесиком мыши"""
        zoom_in_factor = 1.15
        zoom_out_factor = 1 / zoom_in_factor

        # Прокрутка вверх — приближаем, вниз — отдаляем
        if event.angleDelta().y() > 0:
            self.scale(zoom_in_factor, zoom_in_factor)
        else:
            self.scale(zoom_out_factor, zoom_out_factor)

        event.accept()

    def mousePressEvent(self, event):
        """Начало перетаскивания сцены правой кнопкой мыши"""
        if event.button() == Qt.MouseButton.RightButton:
            self._is_panning = True
            self._pan_start_pos = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)  # Меняем курсор на руку
            event.accept()
        else:
            # Левый клик и другие события уходят дальше в сцену (для вашего EventBus)
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        """Процесс перетаскивания сцены"""
        if self._is_panning:
            # Вычисляем смещение курсора
            delta = event.position() - self._pan_start_pos
            self._pan_start_pos = event.position()

            # Сдвигаем позиции скроллбаров виджета
            self.horizontalScrollBar().setValue(
                int(self.horizontalScrollBar().value() - delta.x())
            )
            self.verticalScrollBar().setValue(
                int(self.verticalScrollBar().value() - delta.y())
            )
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        """Конец перетаскивания сцены"""
        if event.button() == Qt.MouseButton.RightButton and self._is_panning:
            self._is_panning = False
            self.unsetCursor()  # Возвращаем стандартный курсор
            event.accept()
        else:
            super().mouseReleaseEvent(event)
