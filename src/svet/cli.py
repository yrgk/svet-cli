from __future__ import annotations

import argparse
import os
import sys
from typing import List, Optional

from .api import YandexIoTClient
from .config import default_config_path, load_config


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="svet", description="Control home lights via Yandex IoT API.")
    parser.add_argument(
        "--config",
        default=None,
        help="Path to config file with device aliases and ids.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    on_parser = subparsers.add_parser("on", help="Turn a light on.")
    on_parser.add_argument("device", help="Device alias from config or raw device id.")

    off_parser = subparsers.add_parser("off", help="Turn a light off.")
    off_parser.add_argument("device", help="Device alias from config or raw device id.")

    bri_parser = subparsers.add_parser("bri", help="Set light brightness.")
    bri_parser.add_argument("device", help="Device alias from config or raw device id.")
    bri_parser.add_argument("value", type=int, help="Brightness value for the device.")

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    token = os.environ.get("YANDEX_IOT_TOKEN")
    if not token:
        parser.error("YANDEX_IOT_TOKEN is not set.")

    config_path = args.config or default_config_path()
    config = load_config(config_path)
    device_id = config.devices.get(args.device, args.device)

    client = YandexIoTClient(token=token)
    try:
        if args.command == "on":
            client.set_on_off(device_id, True)
            print(f"Turned on {args.device}")
        elif args.command == "off":
            client.set_on_off(device_id, False)
            print(f"Turned off {args.device}")
        elif args.command == "bri":
            client.set_brightness(device_id, args.value)
            print(f"Set brightness of {args.device} to {args.value}")
        else:  # pragma: no cover
            parser.error(f"Unknown command: {args.command}")
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
