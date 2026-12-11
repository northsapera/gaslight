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

from smarteventbus import EventBus, Handler, ThreadType

from src.core.abstract_commands import RefreshGraphCommand
from src.ui._transcriptor import Transcriptor
from src.ui.core.customqgraphics import RemoteView, SceneRect, VisualizationContainer
from src.ui.overlap_animation import *
from src.ui.visualizer import *

__all__ = ["create_scene"]


def create_scene(
    bus: EventBus,
    graphrect: SceneRect,
    overlaprect: SceneRect,
    cell_size: float,
    row_height: float,
) -> tuple[RemoteView, ...]:
    """Создает `сцену` со всеми зависимостями. Автоматически подписывает `транскриптор` на событие `"ABSTRACT_COMMAND"`.

    > **Внимание!**\n
    > Данная функция-фабрика - *единственный* корректный способ создать `сцену`. **Строго рекомендуется пользоваться ей.**\
      При несоблюдении этого условия существует риск неправильной инициализации `транскриптора`, что может приводить к *состоянию гонки*.\n
    > *Отсылание команд `сцене` должно происходить **только** через событие `Event(name="ABSTRACT_COMMAND", kwargs={"command": AbstractCommand})`.*


    Args:
        bus (EventBus): Ссылка на экземпляр шины.
        x (int): Настройки QGraphicsView: x.
        y (int): Настройки QGraphicsView: y.
        width (int): Настройки QGraphicsView: width.
        height (int): Настройки QGraphicsView: height.

    Returns:
        GraphView: Кастомный экземпляр QGraphicsView.
    """  # TODO: исправить докстринги
    graph_container = VisualizationContainer()
    graph_view = GraphView(
        x=graphrect.x,
        y=graphrect.y,
        width=graphrect.width,
        height=graphrect.height,
        container=graph_container,
    )
    overlap_container = VisualizationContainer()
    overlap_view = OverlapView(
        x=overlaprect.x,
        y=overlaprect.y,
        width=overlaprect.width,
        height=overlaprect.height,
        cell_size=cell_size,
        row_height=row_height,
        container=overlap_container,
    )

    transcriptor = Transcriptor(
        graph_scene_cache=graph_view.scene_cache,
        graph_container=graph_container,
        overlap_container=overlap_container,
        overlap_scene_cache=overlap_view.scene_cache,
    )

    transcription = Handler(
        func=transcriptor.transcript,
        default_kwargs={"command": RefreshGraphCommand(shape="circle", graph=None)},
        context=ThreadType.DEDICATED,
        strict_order=False,
    )
    doing = Handler(
        func=transcriptor.do,
        context=ThreadType.DEDICATED,
        strict_order=False,
    )

    bus.subscribe(event_data="ABSTRACT_COMMAND", handlers=transcription)
    bus.subscribe(event_data="EXTRA_COMMAND", handlers=doing)

    return graph_view, overlap_view
