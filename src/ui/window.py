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
from collections.abc import Callable

from PySide6.QtCore import QFile, QKeyCombination, QObject, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtUiTools import QUiLoader
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsView,
    QMainWindow,
    QPushButton,
    QTextEdit,
)
from smarteventbus import Event, FlatDict, Handler, bus

from src.core.config import QT_UI_MAINWINDOW_FILE_PATH
from src.ui.visualizer import *


class MainApp(QMainWindow):
    def __init__(
        self,
        view: GraphView,
    ):
        super().__init__()

        loader = QUiLoader()
        ui_file = QFile(QT_UI_MAINWINDOW_FILE_PATH)

        self.ui = loader.load(ui_file, self)
        ui_file.close()

        if not self.ui:  # TODO: изменить на стандартные ошибки, добавить обработку проблем с файлом и другую корректную обработку
            print("Ошибка загрузки UI")
            sys.exit(-1)

        # Делаем загруженный интерфейс центральным окном
        self.setCentralWidget(self.ui)
        self.resize(900, 600)
        self.setWindowTitle("Граф с интерфейсом Qt")

        # 2. Находим стандартный QGraphicsView-заглушку из UI
        old_graphics_view = self.ui.findChild(QGraphicsView, "graphicsView")

        if old_graphics_view is None:
            print("Ошибка поиска QGraphicsView-заглушки")
            sys.exit(-1)  # FIXME:

        # Получаем layout, в котором он лежит, чтобы корректно подменить виджет
        widget_parent = old_graphics_view.parentWidget()
        if widget_parent is None:
            raise RuntimeError()  # FIXME:

        parent_layout = widget_parent.layout()

        if parent_layout is None:
            raise RuntimeError()  # FIXME:

        # 3. Создаем ваш кастомный GraphWindow
        # (он автоматически запустит таймер и настроит сцену)
        self.custom_graph_view = view
        # Заменяем стандартный виджет на ваш кастомный в разметке интерфейса
        parent_layout.replaceWidget(old_graphics_view, self.custom_graph_view)
        old_graphics_view.deleteLater()  # Удаляем старую заглушку

        # 4. Находим текстовый вывод и кнопку по их objectName
        self.text_output = self.ui.findChild(QTextEdit, "textOutput")
        if self.text_output is None:
            raise RuntimeError()  # FIXME:

        self.btn_forward = self.ui.findChild(QPushButton, "btnForward")
        if self.btn_forward is None:
            raise RuntimeError()  # FIXME:

        # Подключаем сигнал нажатия кнопки к обработчику
        self.btn_forward.clicked.connect(self.on_forward_clicked)

        # Настраиваем сигналы
        self.bridge = GraphSignalBridge()
        self.bridge.signal_log.connect(self.text_output.append)

        # Настраиваем шорткаты
        self.enter_shortcut = QShortcut(QKeySequence("Right"), self)
        self.enter_shortcut.activated.connect(self.on_forward_clicked)
        self.circle_shortcut = QShortcut(
            Qt.KeyboardModifier.ShiftModifier | Qt.Key.Key_C, self
        )
        self.circle_shortcut.activated.connect(self.on_circle_refresh_clicked)
        self.spring_shortcut = QShortcut(
            Qt.KeyboardModifier.ShiftModifier | Qt.Key.Key_S, self
        )
        self.spring_shortcut.activated.connect(self.on_spring_refresh_clicked)
        self.spring_shortcut = QShortcut(
            Qt.KeyboardModifier.ShiftModifier | Qt.Key.Key_K, self
        )
        self.spring_shortcut.activated.connect(self.on_kamada_refresh_clicked)

    def on_forward_clicked(self):
        """Обработчик нажатия на кнопку 'Вперед'"""
        if self.text_output is None:
            raise RuntimeError()  # FIXME: Обработка ошибок
        bus.publish(Event(name="ENGINE_SIGNAL", meta=FlatDict(signal="NEXT")))

    def on_circle_refresh_clicked(self):
        """Обработчик нажатия на кнопку 'Распределить по кругу'"""
        if self.text_output is None:
            raise RuntimeError()  # FIXME: Обработка ошибок
        bus.publish(
            Event(name="VISUAL_SIGNAL", meta=FlatDict(signal="REFRESH", shape="circle"))
        )

    def on_spring_refresh_clicked(self):
        """Обработчик нажатия на кнопку 'Распределить графом'"""
        if self.text_output is None:
            raise RuntimeError()  # FIXME: Обработка ошибок
        bus.publish(
            Event(name="VISUAL_SIGNAL", meta=FlatDict(signal="REFRESH", shape="spring"))
        )

    def on_kamada_refresh_clicked(self):
        """Обработчик нажатия на кнопку 'Распределить графом'"""
        if self.text_output is None:
            raise RuntimeError()  # FIXME: Обработка ошибок
        bus.publish(
            Event(
                name="VISUAL_SIGNAL",
                meta=FlatDict(signal="REFRESH", shape="kamada_kawai"),
            )
        )

    def closeEvent(self, event):
        if hasattr(self, "custom_graph_view"):
            self.custom_graph_view.timer.stop()
        event.accept()


class GraphSignalBridge(QObject):
    """
    Транслятор сигналов для безопасной межпотоковой коммуникации с UI графа.
    """

    # Определяем сигналы с нужными типами данных
    signal_add_node = Signal(str, float, float, str, str)  # name, x, y, color, shape
    signal_move_node = Signal(str, float, float)  # name, target_x, target_y
    signal_remove_node = Signal(str)  # name
    signal_add_edge = Signal(str, str)  # source_name, target_name
    signal_log = Signal(str)  # текст для текстового поля

    def __init__(self):
        super().__init__()
