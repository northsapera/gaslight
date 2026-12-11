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
from typing import cast

from PySide6.QtCore import (
    QCoreApplication,
    QDir,
    QFile,
    QFileInfo,
    QKeyCombination,
    QObject,
    QSettings,
    Qt,
    Signal,
)
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtUiTools import QUiLoader
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QGraphicsView,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QTextEdit,
)
from smarteventbus import Event, FlatDict, Handler, bus

from src.core.abstract_commands import PosZoom
from src.core.config import QT_UI_MAINWINDOW_FILE_PATH
from src.ui.core.customqgraphics import RemoteView, SceneRect

QCoreApplication.setOrganizationName("northsapera")
QCoreApplication.setApplicationName("GAsLight")


class MainApp(QMainWindow):
    def __init__(
        self,
        graphview: RemoteView,
        overlapview: RemoteView,
    ):
        super().__init__()

        loader = QUiLoader()
        ui_file = QFile(QT_UI_MAINWINDOW_FILE_PATH)

        self.ui = loader.load(ui_file, self)
        ui_file.close()

        self.settings = QSettings()

        if not self.ui:  # TODO: изменить на стандартные ошибки, добавить обработку проблем с файлом и другую корректную обработку
            print("Ошибка загрузки UI")
            sys.exit(-1)

        # Делаем загруженный интерфейс центральным окном
        self.setCentralWidget(self.ui)
        self.resize(900, 600)
        self.setWindowTitle("GAsLight")

        # 2. Находим стандартный QGraphicsView-заглушку из UI
        old_graphics_graphview = self.ui.findChild(QGraphicsView, "graph_graphicsView")
        old_graphics_overlapview = self.ui.findChild(
            QGraphicsView, "overlap_graphicsView"
        )

        if old_graphics_graphview is None or old_graphics_overlapview is None:
            print("Ошибка поиска QGraphicsView-заглушки")
            sys.exit(-1)  # FIXME:

        # Получаем layout, в котором он лежит, чтобы корректно подменить виджет
        widget_parent = (
            old_graphics_graphview.parentWidget()
        )  # TODO: разделить поиск layout для двух View
        if widget_parent is None:
            raise RuntimeError()  # FIXME:

        parent_layout = widget_parent.layout()

        if parent_layout is None:
            raise RuntimeError()  # FIXME:

        # 3. Создаем ваш кастомный GraphWindow
        # (он автоматически запустит таймер и настроит сцену)
        self.custom_graph_view = graphview
        self.custom_overlap_view = overlapview
        # Заменяем стандартный виджет на ваш кастомный в разметке интерфейса
        parent_layout.replaceWidget(old_graphics_graphview, self.custom_graph_view)
        old_graphics_graphview.deleteLater()  # Удаляем старую заглушку
        parent_layout.replaceWidget(old_graphics_overlapview, self.custom_overlap_view)
        old_graphics_overlapview.deleteLater()  # Удаляем старую заглушку

        # 4. Находим текстовый вывод и кнопку по их objectName
        self.text_output = self.ui.findChild(QTextEdit, "textOutput")
        if self.text_output is None:
            raise RuntimeError()  # FIXME:

        self.fastqpath = self.ui.findChild(QLineEdit, "fastqpath")
        if self.fastqpath is None:
            raise RuntimeError()  # FIXME:
        last_path = cast(str, self.settings.value("last_fastq_file", None))
        self.fastqpath.setText(last_path)

        self.browse = self.ui.findChild(QPushButton, "Browse")
        if self.browse is None:
            raise RuntimeError()  # FIXME:

        self.btn_load = self.ui.findChild(QPushButton, "btnLoad")
        if self.btn_load is None:
            raise RuntimeError()  # FIXME:

        self.btn_forward = self.ui.findChild(QPushButton, "btnForward")
        if self.btn_forward is None:
            raise RuntimeError()  # FIXME:

        # Подключаем сигнал нажатия кнопки к обработчику
        self.browse.clicked.connect(self.browse_fastq)
        self.btn_load.clicked.connect(self.on_load_clicked)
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
        self.poszoomnear_shortcut = QShortcut(QKeySequence("Down"), self)
        self.poszoomnear_shortcut.activated.connect(self.on_poszoom_near_clicked)
        self.poszoomfar_shortcut = QShortcut(QKeySequence("Up"), self)
        self.poszoomfar_shortcut.activated.connect(self.on_poszoom_far_clicked)

    # region gui

    def browse_fastq(self):
        # Читаем последнюю директорию, по умолчанию — домашняя папка
        last_dir = cast(str, self.settings.value("last_fastq_dir", QDir.homePath()))

        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Выберите FASTQ файл",
            last_dir,
            "FASTQ files (*.fastq *.fq);;All files (*)",
        )

        if self.fastqpath is None:
            raise RuntimeError()  # FIXME:

        if file_path:
            # Записываем путь в QLineEdit
            self.fastqpath.setText(file_path)
            # Сохраняем директорию для следующего раза
            current_dir = QFileInfo(file_path).dir().absolutePath()
            self.settings.setValue("last_fastq_dir", current_dir)
            self.settings.setValue("last_fastq_file", file_path)

    def on_load_clicked(self):
        """Обработчик нажатия на кнопку 'Загрузить'"""
        if self.fastqpath is None:
            raise RuntimeError()  # FIXME:
        fastq_path = self.fastqpath.text()

        if self.browse is not None and self.btn_load is not None:
            self.browse.setDisabled(True)
            self.btn_load.setDisabled(True)

        bus.publish(Event(name="START", kwargs={"path": fastq_path}))

    def on_forward_clicked(self):
        """Обработчик нажатия на кнопку 'Вперед'"""
        bus.publish(Event(name="ENGINE_SIGNAL", meta=FlatDict(signal="NEXT")))

    def on_circle_refresh_clicked(self):
        """Обработчик нажатия на кнопку 'Распределить по кругу'"""
        bus.publish(
            Event(name="VISUAL_SIGNAL", meta=FlatDict(signal="REFRESH", shape="circle"))
        )

    def on_spring_refresh_clicked(self):
        """Обработчик нажатия на кнопку 'Распределить графом'"""
        bus.publish(
            Event(name="VISUAL_SIGNAL", meta=FlatDict(signal="REFRESH", shape="spring"))
        )

    def on_kamada_refresh_clicked(self):
        """Обработчик нажатия на кнопку 'Распределить графом'"""
        bus.publish(
            Event(
                name="VISUAL_SIGNAL",
                meta=FlatDict(signal="REFRESH", shape="kamada_kawai"),
            )
        )

    def on_poszoom_near_clicked(self):
        """Обработчик нажатия на кнопку 'Приблизить, сохраняя размеры'"""
        bus.publish(
            Event(
                name="EXTRA_COMMAND",
                kwargs={"command": PosZoom(zoom=0.75)},
            )
        )

    def on_poszoom_far_clicked(self):
        """Обработчик нажатия на кнопку 'Отдалить, сохраняя размеры'"""
        bus.publish(
            Event(
                name="EXTRA_COMMAND",
                kwargs={"command": PosZoom(zoom=1.25)},
            )
        )

    # endregion gui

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
