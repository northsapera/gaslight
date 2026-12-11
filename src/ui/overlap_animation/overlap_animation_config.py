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

from dataclasses import asdict, dataclass

from src.ui.core.customqgraphics import ObjectVisual
from src.utils.hexchanger import argb, modify_hex_color

NT_PALETTE = {
    "A": "#00b300",  # зелёный
    "C": "#1f77b4",  # синий
    "G": "#ff8c00",  # оранжевый
    "T": "#d62728",  # красный
    "U": "#d62728",  # U как T (для РНК)
    "N": "#7f7f7f",  # серый
}
NT_FALLBACK = "#202020"  # для незнакомых символов


@dataclass(frozen=True)
class OverlapVisual(ObjectVisual):
    seq: str
    color: str = argb("#499E9E40")
    line_color: str = argb("#000000")
    line_weight: int = 1
    text_color: str = "atgc"
    font: tuple[str, int] | tuple[str, int, int] | tuple[str, int, int, bool] | None = (
        "Courier New",
        8,
        1000,
    )
    speed: float = 5
    max_shifting_time: float = 2
    text_lod: float = 0.3

    @classmethod
    def create_visual(cls, seq: str, *args, **kwargs) -> OverlapVisual:
        return cls(seq=seq)


overlap_visual_map: dict[str, type[ObjectVisual]] = {
    "base": OverlapVisual,
    "read": OverlapVisual,
    "contig": OverlapVisual,
}
