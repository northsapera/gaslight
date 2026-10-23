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

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

BASE_DIR = Path(__file__).resolve().parents[2]
"""Абсолютный путь к базовой директории"""

QT_UI_MAINWINDOW_FILE_PATH = BASE_DIR / "config/main.ui"


# Способы распределения нод на сцене
LayoutType = Literal["spring", "kamada_kawai", "shell", "spectral", "random"]
GraphShape = Literal[LayoutType, "circle"]
glayouts = {"spring", "circular", "kamada_kawai", "shell", "spectral", "random"}
"""Способы распределения нод на сцене по графу."""
blayouts = {"circle"}
"""Базовые способы распределения нод на сцене."""
all_layouts = glayouts | blayouts
"""Все способы распределения нод на сцене."""


@dataclass
class Sequence:
    name: str
    seq: str
    quality: str
