from __future__ import annotations

import argparse
import os
import re
import shlex
import sys
from pathlib import Path

from .api import YandexIoTClient, brightness_action, power_action
from .config import add_device, default_config_path, edit_alias, load_config
from .output import color_sample, show_devices, show_status, style
from .picker import choose_color


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="svet",
        description="Управление светом через Умный дом Яндекса",
        epilog="Начните с «svet add», чтобы выбрать устройство и дать ему короткое имя.",
    )
    parser.add_argument("--config", type=Path, help="Путь к файлу JSON или YAML")
    commands = parser.add_subparsers(
        title="Команды", dest="command", required=True, metavar="команда"
    )
    listing = commands.add_parser("list", help="Устройства аккаунта и их состояние")
    listing.add_argument(
        "--id", dest="show_id", action="store_true", help="Показать ID устройств"
    )
    add = commands.add_parser("add", help="Добавить устройство по номеру или ID")
    add.set_defaults(show_id=True)
    add.add_argument("alias", nargs="?", help="Короткое имя, например desk")
    add.add_argument(
        "id", nargs="?", help="ID из svet list --id. Без ID откроется выбор устройства"
    )

    rename = commands.add_parser("rename", help="Переименовать локальный псевдоним")
    rename.add_argument("alias", help="Текущее имя")
    rename.add_argument("new_alias", help="Новое имя")
    remove = commands.add_parser(
        "remove", aliases=["rm"], help="Удалить только локальный псевдоним"
    )
    remove.add_argument("alias", help="Имя для удаления")
    remove.set_defaults(new_alias=None)

    batch = commands.add_parser(
        "set",
        help="Изменить настройки одной или нескольких ламп",
        description="Все изменения отправляются одним запросом.",
        epilog="Пример: svet set desk --on --brightness 50 --temp 3000 --next floor --off",
        allow_abbrev=False,
    )
    batch.add_argument(
        "devices", nargs="+", metavar="DEVICE", help="Короткие имена или ID"
    )
    power = batch.add_mutually_exclusive_group()
    power.add_argument(
        "--on", dest="power", action="store_const", const=True, help="Включить"
    )
    power.add_argument(
        "--off", dest="power", action="store_const", const=False, help="Выключить"
    )
    batch.add_argument(
        "--brightness",
        "--bri",
        metavar="N",
        help="Яркость 0–100 или изменение, например +10 или -10",
    )
    color = batch.add_mutually_exclusive_group()
    color.add_argument(
        "--temp", metavar="K", help="Температура белого света в кельвинах"
    )
    color.add_argument("--color", metavar="HEX", help="Цвет, например FF5500")
    color.add_argument("--scene", metavar="ID", help="ID сцены, например ocean")
    batch.add_argument(
        "--next",
        dest="next_group",
        nargs=argparse.REMAINDER,
        help="Другие устройства и их настройки",
    )

    for command, description in [
        ("status", "Состояние, яркость и цвет"),
        ("on", "Включить"),
        ("off", "Выключить"),
        ("toggle", "Переключить"),
        ("bri", "Яркость в процентах, например 60, +10 или -10"),
        ("temp", "Температура белого света в кельвинах"),
        ("color", "Выбрать сцену или цвет стрелками либо указать HEX"),
    ]:
        subparser = commands.add_parser(
            command, help=description, description=description
        )
        subparser.add_argument("device", help="Короткое имя или ID устройства")
        if command == "color":
            subparser.add_argument(
                "value",
                nargs="?",
                metavar="HEX",
                help="Например FF5500. Без HEX откроется меню",
            )
        elif command in {"bri", "temp"}:
            subparser.add_argument("value", help=description)
    return parser


def validate_settings(
    brightness: str | None = None, temp: str | None = None, color: str | None = None
) -> None:
    if brightness is not None and (
        not re.fullmatch(r"[+-]?[0-9]{1,3}", brightness) or abs(int(brightness)) > 100
    ):
        raise ValueError(
            "Укажите яркость от 0 до 100 или изменение, например +10 или -10."
        )
    if temp is not None and not re.fullmatch(r"[1-9][0-9]{0,4}", temp):
        raise ValueError("Укажите температуру в кельвинах, например 3000.")
    if color is not None and not re.fullmatch(r"#?[0-9a-fA-F]{6}", color):
        raise ValueError('Укажите шесть цифр HEX, например FF5500 или "#FF5500".')


def set_devices(
    client: YandexIoTClient, groups: list[argparse.Namespace], aliases: dict[str, str]
) -> None:
    targets = {}
    lookup = set()
    for group in groups:
        validate_settings(group.brightness, group.temp, group.color)
        needs_device = any(
            value is not None for value in (group.temp, group.color, group.scene)
        )
        if group.power is None and group.brightness is None and not needs_device:
            raise ValueError(
                "Укажите хотя бы одну настройку для каждой группы устройств."
            )
        for name in group.devices:
            device_id = aliases.get(name, name)
            if device_id in targets:
                raise ValueError(f"Устройство «{name}» указано несколько раз.")
            targets[device_id] = (name, group)
            if needs_device:
                lookup.add(device_id)

    devices = {}
    if len(lookup) == 1:
        (device_id,) = lookup
        devices[device_id] = client.get_device(device_id)
    elif lookup:
        devices = {device.id: device for device in client.list_devices()}

    actions = {}
    summaries = []
    for device_id, (name, group) in targets.items():
        items = []
        details = []
        if group.power is not None:
            items.append(power_action(group.power))
            details.append("включено" if group.power else "выключено")
        if group.brightness is not None:
            relative = group.brightness.startswith(("+", "-"))
            items.append(brightness_action(int(group.brightness), relative=relative))
            details.append(f"яркость {group.brightness}%")
        if device_id in lookup:
            device = devices.get(device_id)
            if device is None:
                raise ValueError(f"Устройство «{name}» не найдено.")
            if device.offline:
                raise RuntimeError(f"Нет связи с «{device.name}».")
            if group.temp is not None:
                items.append(device.temperature_action(int(group.temp)))
                details.append(f"{group.temp} К")
            elif group.color is not None:
                rgb = int(group.color.removeprefix("#"), 16)
                items.append(device.color_action(rgb))
                details.append(color_sample(rgb))
            else:
                items.append(device.scene_action(group.scene))
                details.append(group.scene)
        actions[device_id] = items
        summaries.append((name, " · ".join(details)))

    client.send_actions(actions)
    for name, summary in summaries:
        print(style("✓", "32"), style(name, "1"), " · ", summary)


def control(client: YandexIoTClient, args: argparse.Namespace, device_id: str) -> None:
    command = args.command
    if command == "bri":
        validate_settings(brightness=args.value)
        relative = args.value.startswith(("+", "-"))
        client.set_brightness(device_id, int(args.value), relative=relative)
        result = f"яркость {args.value}%"
    elif command in {"on", "off"}:
        client.set_on_off(device_id, command == "on")
        result = "включено" if command == "on" else "выключено"
    else:
        if command == "color":
            validate_settings(color=args.value)
        if command == "temp":
            validate_settings(temp=args.value)
        device = client.get_device(device_id)
        if command == "status":
            show_status(device, args.device)
            return
        if device.offline:
            raise RuntimeError(f"Нет связи с «{device.name}».")
        if command == "toggle":
            if device.on is None:
                raise RuntimeError("Устройство не сообщило, включено ли оно.")
            client.set_on_off(device_id, not device.on)
            result = "выключено" if device.on else "включено"
        elif command == "temp":
            client.set_temperature(device, int(args.value))
            result = f"{args.value} К"
        elif command == "color" and args.value is None:
            preset = choose_color(device)
            if preset is None:
                print("Отменено.")
                return
            if preset.kind == "scene":
                client.set_scene(device, str(preset.value))
            elif preset.kind == "temperature_k":
                client.set_temperature(device, int(preset.value))
            else:
                client.set_color(device, int(preset.value))
            result = preset.name
        elif command == "color":
            rgb = int(args.value.removeprefix("#"), 16)
            client.set_color(device, rgb)
            result = color_sample(rgb)
    print(style("✓", "32"), style(args.device, "1"), " · ", result)


def register_device(config: Path | None, alias: str, device_id: str) -> None:
    add_device(config or default_config_path(), alias, device_id)
    command = ["svet"]
    if config:
        command.extend(["--config", str(config)])
    command.extend(["status", alias])
    print(style("✓", "32"), f"Добавлено «{alias}»  ·  {shlex.join(command)}")


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        path = args.config.expanduser() if args.config else default_config_path()
        if args.command in {"rename", "remove", "rm"}:
            edit_alias(path, args.alias, args.new_alias)
            if args.new_alias is None:
                print(style("✓", "32"), f"Удалён псевдоним «{args.alias}»")
            else:
                print(style("✓", "32"), f"{args.alias}  →  {args.new_alias}")
            return 0
        if args.command == "add" and args.id is not None:
            register_device(args.config, args.alias, args.id)
            return 0

        token = os.environ.get("YANDEX_IOT_TOKEN")
        if not token:
            parser.error("Задайте YANDEX_IOT_TOKEN для доступа к Умному дому Яндекса.")
        client = YandexIoTClient(token)
        browsing = args.command in {"list", "add"}
        aliases = {}
        if path.exists() or (args.config and args.command != "add"):
            aliases = load_config(path).devices

        if args.command == "set":
            groups = [args]
            while groups[-1].next_group is not None:
                groups.append(parser.parse_args(["set", *groups[-1].next_group]))
            set_devices(client, groups, aliases)
            return 0
        if not browsing:
            control(client, args, aliases.get(args.device, args.device))
            return 0

        devices = sorted(
            client.list_devices(), key=lambda device: device.name.casefold()
        )
        if not devices:
            print("В аккаунте нет устройств.")
            return 1 if args.command == "add" else 0
        show_devices(devices, aliases, show_id=args.show_id)
        if args.command == "list":
            if sys.stdout.isatty():
                print(style("\nsvet add  ·  выбрать устройство и дать ему имя", "2"))
            return 0

        while True:
            choice = input("\nНомер устройства › ").strip()
            if choice.isdecimal() and 1 <= int(choice) <= len(devices):
                device = devices[int(choice) - 1]
                break
            message = f"Выберите номер от 1 до {len(devices)}."
            if not sys.stdin.isatty():
                raise ValueError(message)
            print(message, file=sys.stderr)
        alias = args.alias or input("Короткое имя › ").strip()
        register_device(args.config, alias, device.id)
    except (EOFError, KeyboardInterrupt):
        print("\nОтменено.", file=sys.stderr)
        return 130
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
