from __future__ import annotations

import argparse
import os
import sys

from .api import YandexIoTClient
from .config import default_config_path, load_config


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="svet", description="Control home lights via Yandex IoT API."
    )
    parser.add_argument(
        "--config", help="Path to config file with device aliases and ids."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    for command, description in [
        ("on", "Turn a light on."),
        ("off", "Turn a light off."),
        ("bri", "Set light brightness."),
    ]:
        subparser = subparsers.add_parser(command, help=description)
        subparser.add_argument(
            "device", help="Device alias from config or raw device id."
        )
        if command == "bri":
            subparser.add_argument(
                "value", type=int, help="Brightness value for the device."
            )

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    token = os.environ.get("YANDEX_IOT_TOKEN")
    if not token:
        parser.error("YANDEX_IOT_TOKEN is not set.")

    try:
        config = load_config(args.config or default_config_path())
        device_id = config.devices.get(args.device, args.device)
        client = YandexIoTClient(token)

        if args.command == "bri":
            client.set_brightness(device_id, args.value)
            print(f"Set brightness of {args.device} to {args.value}")
        else:
            client.set_on_off(device_id, args.command == "on")
            print(f"Turned {args.command} {args.device}")
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
