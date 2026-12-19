from __future__ import annotations

import os
import select
import shutil
import sys

from .api import Device
from .output import style, swatch
from .palette import Preset, palette


def read_key(fd: int) -> str:
    key = os.read(fd, 1)
    if not key:
        raise EOFError
    if key in (b"\r", b"\n"):
        return "enter"
    if key != b"\x1b":
        return ""
    # A standalone Esc cancels. Arrow keys start with Esc [ or Esc O.
    if not select.select([fd], [], [], 0.1)[0]:
        return "esc"
    if os.read(fd, 1) not in (b"[", b"O") or not select.select([fd], [], [], 0.1)[0]:
        return ""
    return {b"A": "up", b"B": "down", b"C": "right", b"D": "left"}.get(
        os.read(fd, 1), ""
    )


def choose_color(device: Device) -> Preset | None:
    groups = palette(device)
    if not groups:
        raise ValueError("Устройство не предоставляет доступных цветов или сцен.")
    if not sys.stdin.isatty() or not sys.stdout.isatty() or os.getenv("TERM") == "dumb":
        raise ValueError(
            "Для выбора нужен терминал. Можно указать HEX, например FF5500."
        )

    import termios
    import tty

    titles = list(groups)
    tab = index = 0
    fd = sys.stdin.fileno()
    original = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        # Keep the menu off the shell's scrollback and restore the cursor on exit.
        print("\033[?1049h\033[?25l", end="")
        while True:
            width, height = shutil.get_terminal_size()
            if width < 32 or height < 8:
                raise ValueError("Расширьте окно терминала хотя бы до 32 × 8.")
            items = groups[titles[tab]]
            size = max(1, height - 7)
            start = max(0, min(index - size // 2, len(items) - size))
            tabs = [
                style(f"[{title}]", "1;36") if i == tab else style(title, "2")
                for i, title in enumerate(titles)
            ]
            lines = [
                "  " + style("svet", "1") + "  ·  " + device.name[: width - 16],
                "",
                "  " + "  ".join(tabs),
                "",
            ]
            for i, item in enumerate(items[start : start + size], start):
                marker = style("❯", "1;36") if i == index else " "
                chips = "".join(swatch(c, 4 // len(item.swatch)) for c in item.swatch)
                name = item.name[:16].ljust(16)
                if i == index:
                    name = style(name, "1;36")
                detail = style(item.detail[: width - 29], "2") if width >= 40 else ""
                lines.append(f"  {marker}  {chips}  {name} {detail}")
            hint = "↑↓ выбор   ←→ раздел   Enter применить   Esc отмена"
            if width < 56:
                hint = "↑↓   ←→   Enter   Esc"
            lines.extend(["", "  " + style(hint, "2")])
            print("\033[H\033[J" + "\n".join(lines), end="", flush=True)

            key = read_key(fd)
            if key == "esc":
                return None
            if key == "enter":
                return items[index]
            if key in {"left", "right"}:
                tab = (tab + (1 if key == "right" else -1)) % len(titles)
                index = 0
            elif key in {"up", "down"}:
                index = (index + (1 if key == "down" else -1)) % len(items)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, original)
        print("\033[?25h\033[?1049l", end="", flush=True)
