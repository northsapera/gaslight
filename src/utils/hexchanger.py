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

"""Эти утилиты созданы для работы с цветом."""


def argb(hex: str) -> str:
    # Убираем символ '#', если он есть
    hex_str = hex.lstrip("#")

    if len(hex_str) == 8:
        # RGBA -> ARGB: переносим последние 2 символа (alpha) в начало
        alpha = hex_str[-2:]
        rgb = hex_str[:-2]

        return f"#{alpha}{rgb}"
    else:
        return f"#{hex}"


def rgba(hex: str) -> str:
    # Убираем символ '#', если он есть
    hex_str = hex.lstrip("#")

    if len(hex_str) == 8:
        # ARGB -> RGBA: переносим первые 2 символа (alpha) в самый конец
        alpha = hex_str[:2]
        rgb = hex_str[2:]
        return f"#{rgb}{alpha}"

    return hex


def modify_hex_color(
    hex_color: str,
    dr: int = 0,
    dg: int = 0,
    db: int = 0,
    da: int = 0,
    ARGB: bool = True,
) -> str:
    """Раскладывает HEX-цвет в RGBA, точечно меняет переданные значения (от 0 до 255) и собирает обратно в строку #RRGGBBAA."""
    hex_color = hex_color.lstrip("#")

    if ARGB:
        hex_color = rgba(hex_color)

    # Если передано только #RRGGBB (6 символов), дописываем FF (полная видимость)
    if len(hex_color) == 6:
        hex_color += "FF"

    # Распаковываем текущие значения из шестнадцатеричного формата в целые числа
    current_r = int(hex_color[0:2], 16)
    current_g = int(hex_color[2:4], 16)
    current_b = int(hex_color[4:6], 16)
    current_a = int(hex_color[6:8], 16)

    # Заменяем значения, если они были переданы в аргументах
    final_r = dr + current_r
    final_g = dg + current_g
    final_b = db + current_b
    final_a = da + current_a

    # Страховка, чтобы значения не выходили за рамки 0-255
    final_r = max(0, min(255, final_r))
    final_g = max(0, min(255, final_g))
    final_b = max(0, min(255, final_b))
    final_a = max(0, min(255, final_a))

    if ARGB:
        # Собираем обратно в формате ARGB (#AARRGGBB), который понимает Qt
        return f"#{final_a:02x}{final_r:02x}{final_g:02x}{final_b:02x}".upper()
    # Собираем обратно в строку вида #RRGGBBAA (в верхнем регистре)
    return f"#{final_r:02x}{final_g:02x}{final_b:02x}{final_a:02x}".upper()
