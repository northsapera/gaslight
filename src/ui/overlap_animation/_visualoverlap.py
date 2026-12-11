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

""" """

from __future__ import annotations

import math
import warnings
from dataclasses import dataclass
from typing import Any, Literal, cast

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPen, QTransform
from PySide6.QtWidgets import (
    QGraphicsItem,
    QGraphicsView,
    QStyleOptionGraphicsItem,
)

from src.ui.core.customqgraphics import *
from src.ui.overlap_animation.overlap_animation_config import NT_FALLBACK, NT_PALETTE


@dataclass(frozen=True)
class ReadDraft(Draft):
    seq: str
    x: float
    y: float
    color: QColor | str | Literal["atgc"] = "#0793AC"
    line_color: QColor | str = "#000000"
    line_weight: int = 1
    text_color: QColor | str = "#FFFFFF"
    font: (
        QFont
        | tuple[str, int]
        | tuple[str, int, int]
        | tuple[str, int, int, bool]
        | None
    ) = None
    speed: float = 0.5
    max_shifting_time: float = 10
    text_lod: float = 0.3
    parent_name: str | None = None

    @property
    def kwargs(self) -> dict[str, Any]:
        # Возвращаем всё, кроме name
        return {
            "seq": self.seq,
            "x": self.x,
            "y": self.y,
            "color": self.color,
            "line_color": self.line_color,
            "line_weight": self.line_weight,
            "text_color": self.text_color,
            "font": self.font,
            "speed": self.speed,
            "max_shifting_time": self.max_shifting_time,
            "text_lod": self.text_lod,
            "parent_name": self.parent_name,
        }

    def create(self, cell_size: float = 1, row_height: float = 1) -> Read:
        return Read(
            name=self.name, cell_size=cell_size, row_height=row_height, **self.kwargs
        )


class Read(QGraphicsItem):
    def __init__(
        self,
        name: str,
        seq: str,
        x: float,
        y: float,
        cell_size: float,
        row_height: float,
        color: QColor | str,
        line_color: QColor | str = "#000000",
        line_weight: int = 1,
        text_color: QColor | str | Literal["atgc"] = "#FFFFFF",
        font: QFont
        | tuple[str, int]
        | tuple[str, int, int]
        | tuple[str, int, int, bool]
        | None = None,
        speed: float = 0.5,
        max_shifting_time: float = 10,
        text_lod: float = 0.3,
        parent_name: str | None = None,
        parent: QGraphicsItem | None = None,
    ):
        super().__init__(parent)
        self.setData(0, name)

        self.parent_name = parent_name

        self._cell_size = cell_size
        self._row_height = row_height

        self.name = name
        self.seq = seq
        self.hint = name
        self.setToolTip(self.hint)

        self.setPos(x, y)

        self.target_pos: QPointF = self.pos()
        self._cur_target_pos: QPointF | None = None
        self.speed = speed
        self.max_shifting_time = max_shifting_time

        self.dx = 0
        self.dy = 0

        self.color = color if isinstance(color, QColor) else QColor(color)
        self.target_color = self.color

        self.line_color = (
            line_color if isinstance(line_color, QColor) else QColor(line_color)
        )
        self.line_weight = line_weight

        self.alive = True

        if isinstance(text_color, str) and text_color.lower() == "atgc":
            # маркер: рисовать буквы в стандартной палитре нуклеотидов
            self.text_color: QColor | str = text_color.lower()
        else:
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

    # region Работа с координатной сеткой (масштабирование)

    def setPos(self, x: float = 0, y: float = 0, abs: bool = False) -> None:  # pyright: ignore[reportIncompatibleMethodOverride]
        if abs:
            return super().setPos(x, y)

        if isinstance(x, QPointF):
            x, y = x.toTuple()
        elif isinstance(x, tuple):
            x, y = x
        return super().setPos(x * self._cell_size, y * self._row_height)

    def setX(self, x: float, abs: bool = False) -> None:
        if abs:
            return super().setX(x)

        return super().setX(x * self._cell_size)

    def setY(self, y: float, abs: bool = False) -> None:
        if abs:
            return super().setY(y)

        return super().setY(y * self._row_height)

    def scenePos(self) -> QPointF:
        non_normalized = super().scenePos()
        normalized = (
            non_normalized.x() / self._cell_size,
            non_normalized.y() / self._row_height,
        )
        return QPointF(*normalized)

    def pos(self) -> QPointF:
        non_normalized = super().pos()
        normalized = (
            non_normalized.x() / self._cell_size,
            non_normalized.y() / self._row_height,
        )
        return QPointF(*normalized)

    # endregion Работа с координатной сеткой (масштабирование)

    def _get_parent(self, parent_name: str | None) -> QGraphicsItem | None:
        if parent_name is None:
            return None

        scene = self.scene()

        items: dict[str, QGraphicsItem] | None = getattr(
            scene, "existing_objects", None
        )
        if items is None:
            items_method = getattr(scene, "items", None)
            if items_method is not None:
                if callable(items_method):
                    items = cast(dict[str, QGraphicsItem], items_method())
                else:
                    items = items_method

        if items is not None:
            try:
                parent = items[parent_name]
                return parent
            except KeyError:
                warnings.warn(
                    f"Received the wrong parent name! Returned the Scene parent (None).\nReceived: {parent_name}, available items: {[items.keys()]}"
                )
                return None
        else:
            warnings.warn(
                f"Unable to retrieve the list of scene objects! The object is not attached to a scene, or the scene lacks an 'items' method.\nScene: {self.scene()}"
            )
            return None

    @property
    def object_type(self) -> str:
        return self.__class__.__name__

    def to_dict(self):
        return {
            # Основные данные и текст
            "name": self.name,
            "object_type": self.object_type,
            # Позиционирование и геометрия
            "pos": (self.pos().x(), self.pos().y()),
            "target_pos": (self.target_pos.x(), self.target_pos.y()),
            "dx": self.dx,
            "dy": self.dy,
            "cell_size": self._cell_size,
            "row_height": self._row_height,
            "speed": self.speed,
            "parent_name": self.parent_name,
            # Анимация и состояние
            "alive": self.alive,
            # Цвета (конвертируем QColor в HEX-строку, например "#ff0000")
            "color": self.color.name(),
            "target_color": self.target_color.name(),
            "line_color": self.line_color.name(),
            "line_weight": self.line_weight,
            # Текст и шрифт
            "text_color": getattr(
                self.text_color,
                "name",
                self.text_color if isinstance(self.text_color, str) else "",
            ),
            "font": {
                "family": self.font.family(),
                "pointSize": self.font.pointSize(),
                "bold": self.font.bold(),
                "italic": self.font.italic(),
            },
            "text_lod": self.text_lod,
        }

    # region Обязательные методы

    def _sequence_rect(self) -> QRectF:
        """Геометрия рида: ряд из len(seq) клеток, отцентрированный в origin."""
        width = len(self.seq) * self._cell_size
        height = self._row_height
        return QRectF(0, 0, width, height)

    def _fitted_font(self) -> QFont:
        """Шрифт, при котором одна буква максимально заполняет клетку cell_size × row_height."""
        font = QFont(self.font)
        base_px = 100
        font.setPixelSize(base_px)
        fm = QFontMetrics(font)

        # «M» — опорный (широкий) символ: любая буква поместится в клетку,
        # а размер шрифта остаётся одинаковым во всех клетках (сетка ровная).
        ref_w = fm.horizontalAdvance("M")
        ref_h = fm.ascent() + fm.descent()
        if ref_w <= 0 or ref_h <= 0:
            return font

        scale = min(self._cell_size / ref_w, self._row_height / ref_h)
        font.setPixelSize(max(1, round(base_px * scale)))
        return font

    def boundingRect(self) -> QRectF:
        return self._sequence_rect()

    def paint(self, painter, option, widget=None):
        """Отрисовка рида: один ряд клеток с буквами последовательности."""
        rect = self._sequence_rect()
        left, top = rect.left(), rect.top()

        use_palette = (
            isinstance(self.text_color, str) and self.text_color.lower() == "atgc"
        )

        lod = QStyleOptionGraphicsItem.levelOfDetailFromTransform(
            painter.worldTransform()
        )
        show_letters = lod > self.text_lod

        pen = QPen(self.line_color)
        pen.setWidth(self.line_weight)

        # 1. Рамка и фон всей фигуры.
        painter.setPen(pen)
        painter.setBrush(self.color)
        painter.drawRect(rect)

        if not self.seq:
            return

        # 2a. Мелкий масштаб + палитра: вместо букв — разноцветные ячейки.
        if use_palette and not show_letters:
            for i, char in enumerate(self.seq):
                cell = QRectF(
                    left + i * self._cell_size,
                    top,
                    self._cell_size,
                    self._row_height,
                )
                color = QColor(NT_PALETTE.get(char.upper(), NT_FALLBACK))
                color.setAlpha(min(round(self.color.alpha() * 1.5), 255))
                # Косметическое перо того же цвета — убирает швы между клетками.
                painter.setPen(QPen(color, 0))
                painter.setBrush(color)
                painter.drawRect(cell)

            # Возвращаем рамку наверх — заливки клеток перекрыли её.
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(rect)

        # 2b. Внутренние вертикальные разделители клеток.
        if self.line_weight > 0 and len(self.seq) > 1:
            painter.setPen(pen)
            bottom = top + self._row_height
            for i in range(1, len(self.seq)):
                x = left + i * self._cell_size
                painter.drawLine(QPointF(x, top), QPointF(x, bottom))

        # 3. Буквы — только когда масштаб достаточно крупный.
        if not show_letters:
            return

        painter.setFont(self._fitted_font())

        for i, char in enumerate(self.seq):
            cell = QRectF(
                left + i * self._cell_size,
                top,
                self._cell_size,
                self._row_height,
            )
            if use_palette:
                painter.setPen(NT_PALETTE.get(char.upper(), NT_FALLBACK))
            else:
                painter.setPen(self.text_color)
            painter.drawText(
                cell,
                Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextDontClip,
                char,
            )

    # endregion Обязательные методы

    def recalculate_parent(self, parent: QGraphicsItem | None):
        """Смена родителя с пересчетом положения на сцене (остается на месте)"""

        if self.parentItem() == parent:
            return

        # 1. Запоминаем полную трансформацию элемента в координатах сцены
        scene_transform = self.sceneTransform()

        # 2. Устанавливаем нового родителя
        self.setParentItem(cast(QGraphicsItem, parent))

        # 3. Вычисляем желаемую локальную трансформацию (local -> parent)
        if parent is not None:
            parent_inverted, ok = parent.sceneTransform().inverted()
            if not ok:
                return
            local_transform = parent_inverted * scene_transform
        else:
            # Без родителя локальная трансформация совпадает со сценовой
            local_transform = scene_transform

        # 4. Раскладываем её на pos() и transform().
        #    Qt строит локальную трансформацию как translate(pos) * transform(),
        #    поэтому pos берём из образа начала координат,
        #    а transform — это то, что остаётся после снятия трансляции.
        new_pos = local_transform.map(QPointF(0, 0))
        new_transform = (
            QTransform(1, 0, 0, 1, -new_pos.x(), -new_pos.y()) * local_transform
        )
        # (эквивалент: QTransform.fromTranslate(-new_pos.x(), -new_pos.y()) * local_transform)

        cur_pos = self.pos()

        diff_x = new_pos.x() / self._cell_size - cur_pos.x()
        diff_y = new_pos.y() / self._row_height - cur_pos.y()

        self.setPos(*new_pos.toTuple(), abs=True)
        self.setTransform(new_transform)
        self.target_pos = QPointF(
            self.target_pos.x() + diff_x, self.target_pos.y() + diff_y
        )

    def _shifting(self):
        self_pos = self.pos()

        diff_x = self.target_pos.x() - self_pos.x()
        diff_y = self.target_pos.y() - self_pos.y()

        if not diff_x and not diff_y:
            return

        dist = math.hypot(diff_x, diff_y)

        # Знак проекции текущей скорости на направление к цели:
        #   > 0 — движемся к цели,
        #   <= 0 — либо проскочили цель (вектор развернулся),
        #          либо dx/dy обнулились (телепорт) и мы стоим на месте,
        #          хотя dist != 0.
        velocity_dot_target = self.dx * diff_x + self.dy * diff_y
        needs_recompute = (
            self._cur_target_pos is None
            or self.target_pos != self._cur_target_pos
            or velocity_dot_target <= 0
        )

        # 1. Пересчёт шага при смене цели, при потере направления (телепорт)
        #    или при проскоке цели — чтобы dx/dy гарантированно смотрели
        #    в сторону актуальной цели.
        if needs_recompute:
            self._cur_target_pos = QPointF(self.target_pos)
            effective_speed = max(self.speed, dist / (self.max_shifting_time / 2))
            self.dx = effective_speed * diff_x / dist
            self.dy = effective_speed * diff_y / dist

        # 2. Прилипание: если оставшееся расстояние не больше нашего шага —
        #    доводим точно в цель и сбрасываем состояние.
        step = math.hypot(self.dx / self._cell_size, self.dy / self._row_height)
        if dist <= step:
            self.setPos(*self.target_pos.toTuple())
            self.dx = 0
            self.dy = 0
            self._cur_target_pos = None
            return

        self.moveBy(self.dx, self.dy)

    def _check_parent(self):
        parent = self.parentItem()
        if (parent is None and self.parent_name is not None) or (
            parent is not None and self.parent_name != self.parentItem().data(0)
        ):
            self.recalculate_parent(self._get_parent(self.parent_name))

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

        easing_factor = 1 / self.max_shifting_time

        new_r = cur_r + diff_r * easing_factor
        new_g = cur_g + diff_g * easing_factor
        new_b = cur_b + diff_b * easing_factor
        new_a = cur_a + diff_a * easing_factor

        self.color.setRgbF(new_r, new_g, new_b, new_a)
        self.update()

    def _check_living(self):
        if not self.alive:
            if self.color != QColor("00000000") and self.target_color != QColor(
                "00000000"
            ):
                self.target_color = QColor("00000000")

            elif self.color == QColor("00000000") and not self.childItems():
                scene = self.scene()
                if scene is not None:
                    scene.removeItem(self)

    def advance(self, phase: int) -> None:
        if phase == 0:
            self._check_living()
            self._check_parent()

            return super().advance(phase)

        self._shifting()
        self._change_color()

        return super().advance(phase)

    # region Методы целеполагания

    def set_parent_name(self, parent_name: str | None):
        self.parent_name = parent_name

    def set_target_pos(self, point: QPointF | tuple[float, float]):
        if isinstance(point, QPointF):
            self.target_pos = point
        else:
            self.target_pos = QPointF(*point)

    def kill(self):  # TODO: сделать ожидание (блокиратор) бездетности
        self.alive = False

    @property
    def target_map(self):
        return {"parent_name": self.set_parent_name, "point": self.set_target_pos}

    # endregion Методы целеполагания


class OverlapScene(RemoteScene):
    def __init__(
        self,
        x,
        y,
        width,
        height,
        cache: SceneCache,
        /,
        cell_size: float,
        row_height: float,
    ):
        super().__init__(x, y, width, height, cache)

        self._cell_size = cell_size
        self._row_height = row_height

        self.changed.connect(self.expand_scene_rect)

    def expand_scene_rect(self):
        rect = self.itemsBoundingRect()
        rect.setTopLeft(QPointF(0, 0))
        self.setSceneRect(self.sceneRect().united(rect))


class OverlapView(RemoteView):
    def __init__(
        self,
        x: float,
        y: float,
        cell_size: float,
        row_height: float,
        width: float,
        height: float,
        container: VisualizationContainer | None = None,
        parent=None,
    ):
        self._cell_size = cell_size
        self._row_height = row_height

        super().__init__(
            x,
            y,
            width,
            height,
            container,
            parent,
            scene_type=OverlapScene,
            scene_kwargs={"cell_size": self._cell_size, "row_height": self._row_height},
            items_external_kwargs={
                ReadDraft: {
                    "cell_size": self._cell_size,
                    "row_height": self._row_height,
                }
            },
        )

        # ВАЖНО: зум и скейл относительно курсора
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.centerOn(0, 0)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)

        # Переменные для перетаскивания сцены правой кнопкой мыши
        self._is_panning = False
        self._pan_start_pos = QPointF()

    # region Масштабирование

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

    # endregion Масштабирование
