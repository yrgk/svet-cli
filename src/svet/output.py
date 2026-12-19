from __future__ import annotations

import os
import re
import shutil
import sys
import unicodedata

from .api import Device
from .palette import SCENES


def style(text: str, code: str) -> str:
    if (
        not sys.stdout.isatty()
        or "NO_COLOR" in os.environ
        or os.getenv("TERM") == "dumb"
    ):
        return text
    return f"\033[{code}m{text}\033[0m"


def swatch(rgb: int, width: int = 2) -> str:
    r, g, b = rgb.to_bytes(3, "big")
    return style("█" * width, f"38;2;{r};{g};{b}")


def color_sample(rgb: int) -> str:
    return swatch(rgb) + f" #{rgb:06X}"


def power(device: Device) -> str:
    if device.offline:
        return style("○ нет связи", "31")
    if device.on is None:
        return style("— нет данных", "2")
    if device.on:
        return style("● включено", "32")
    return style("○ выключено", "2")


def display_width(text: str) -> int:
    plain = re.sub(r"\x1b\[[0-9;]*m", "", text)
    return sum(
        2 if unicodedata.east_asian_width(char) in {"W", "F"} else 1
        for char in plain
        if not unicodedata.combining(char)
    )


def show_devices(
    devices: list[Device], aliases: dict[str, str], *, show_id: bool = False
) -> None:
    print(style(f"Устройства  ·  {len(devices)}", "1"), end="\n\n")
    headers = ["№", "Устройство", "Комната", "Псевдоним", "Состояние", "Яркость"]
    if show_id:
        headers.append("ID")
    rows = []
    for number, device in enumerate(devices, 1):
        names = [name for name, device_id in aliases.items() if device_id == device.id]
        brightness = "—"
        if device.brightness is not None and not device.offline:
            brightness = f"{device.brightness:g}%"
        row = [
            str(number),
            style(device.name if device.name != device.id else "Без имени", "1"),
            device.room or "—",
            style(", ".join(names), "36") if names else "—",
            power(device),
            brightness,
        ]
        if show_id:
            row.append(style(device.id, "2"))
        rows.append(row)

    widths = [max(map(display_width, column)) for column in zip(headers, *rows)]
    columns = shutil.get_terminal_size().columns
    gap = "  "
    total = sum(widths) + len(gap) * (len(widths) - 1)
    separate_id = show_id and total > columns
    if separate_id:
        total -= widths.pop() + len(gap)

    if total > columns:
        for number, name, *details in rows:
            print(f"{number}  {name}")
            for value in details:
                if value != "—":
                    print("   " + value)
            print()
        return

    for index, row in enumerate([headers, *rows]):
        line = gap.join(
            value + " " * (width - display_width(value))
            for value, width in zip(row, widths)
        )
        if index == 0:
            print(style(line.rstrip(), "1"))
            print(style("─" * total, "2"))
        else:
            print(line.rstrip())
            if separate_id:
                print(" " * (widths[0] + len(gap)) + row[-1])


def show_status(device: Device, alias: str) -> None:
    label = style(device.name, "1")
    if alias not in (device.id, device.name):
        label += "  " + style(alias, "36")
    print(f"{label}  ·  {power(device)}")
    if device.offline:
        return
    if device.brightness is not None:
        filled = round(device.brightness / 5)
        bar = style("━" * filled, "33") + style("─" * (20 - filled), "2")
        print(f"  Яркость       {bar}  {device.brightness:g}%")
    if device.temperature is not None:
        print(f"  Температура   {device.temperature:g} К")
    if device.rgb is not None:
        print(f"  Цвет          {color_sample(device.rgb)}")
    if device.scene:
        name = SCENES[device.scene][0] if device.scene in SCENES else device.scene
        print(f"  Сцена         {name}")
