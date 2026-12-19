from __future__ import annotations

from dataclasses import dataclass

from .api import Device

# Yandex supplies scene IDs. Swatches are illustrations, not the lamp's animation.
SCENES = {
    "alarm": ("Тревога", 0xFF2D32, 0xFF9124),
    "alice": ("Алиса", 0x8739FF, 0xDE80FF),
    "candle": ("Свеча", 0xFF8124, 0xFFDC87),
    "dinner": ("Ужин", 0xF57C49, 0xFFCD84),
    "fantasy": ("Фантазия", 0xEF65FF, 0x6595FF),
    "garland": ("Гирлянда", 0xFF445B, 0x46DF83),
    "jungle": ("Джунгли", 0x00AE74, 0xA6EC38),
    "movie": ("Кино", 0x7351CC, 0xEF658C),
    "neon": ("Неон", 0xFF29BE, 0x00E8FF),
    "night": ("Ночь", 0x4A54C4, 0x999BFF),
    "ocean": ("Океан", 0x2773FF, 0x28EBD5),
    "party": ("Вечеринка", 0xFF367D, 0xC587FF),
    "reading": ("Чтение", 0xFFCC8F, 0xFFF9E5),
    "rest": ("Отдых", 0xFFAD64, 0xFF8080),
    "romance": ("Романтика", 0xFA3467, 0xFFA5CD),
    "siren": ("Сирена", 0xFF384A, 0x437CFF),
}

# https://yandex.ru/dev/dialogs/smart-home/doc/ru/concepts/color_setting
WHITES = {
    1500: ("Огненный белый", 0xFF6D00),
    2700: ("Мягкий белый", 0xFFA757),
    3400: ("Тёплый белый", 0xFFC184),
    4500: ("Белый", 0xFFDCB7),
    5600: ("Дневной белый", 0xFFF1DE),
    6500: ("Холодный белый", 0xFFFFFC),
    7500: ("Туманный белый", 0xE6EBFF),
    9000: ("Небесный белый", 0xCFDEFF),
}

COLORS = {
    "Красный": 0xFF0000,
    "Оранжевый": 0xFF5500,
    "Янтарный": 0xFFAA00,
    "Жёлтый": 0xFFFF00,
    "Зелёный": 0x00FF00,
    "Мятный": 0x00FF99,
    "Бирюзовый": 0x00FFDD,
    "Голубой": 0x00AAFF,
    "Синий": 0x0000FF,
    "Фиолетовый": 0x8800FF,
    "Пурпурный": 0xFF00FF,
    "Розовый": 0xFF3388,
}


@dataclass(frozen=True)
class Preset:
    kind: str
    name: str
    value: str | int
    swatch: tuple[int, ...]
    detail: str


def palette(device: Device) -> dict[str, list[Preset]]:
    groups = {}
    if device.scenes:
        scenes = []
        for scene in device.scenes:
            name, left, right = SCENES.get(scene, (scene, 0x888888, 0xBBBBBB))
            scenes.append(Preset("scene", name, scene, (left, right), scene))
        groups["Сцены"] = scenes
    if device.temperature_range:
        low, high = device.temperature_range
        whites = [
            Preset("temperature_k", name, kelvin, (rgb,), f"{kelvin} К")
            for kelvin, (name, rgb) in WHITES.items()
            if low <= kelvin <= high
        ]
        if whites:
            groups["Белый свет"] = whites
    if device.color_model in {"rgb", "hsv"}:
        groups["Цвета"] = [
            Preset("rgb", name, rgb, (rgb,), f"#{rgb:06X}")
            for name, rgb in COLORS.items()
        ]
    return groups
