from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Config:
    devices: dict[str, str]


def default_config_path() -> Path:
    return Path.home() / ".config" / "svet" / "devices.json"


def load_config(path: str | Path) -> Config:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {path}")

    raw = path.read_text(encoding="utf-8")
    suffix = path.suffix.lower()
    if suffix == ".json":
        data = json.loads(raw)
    elif suffix in {".yml", ".yaml"}:
        try:
            import yaml
        except ImportError as exc:
            raise RuntimeError(
                "YAML config requires PyYAML. Install it or use JSON instead."
            ) from exc
        try:
            data = yaml.safe_load(raw)
        except yaml.YAMLError as exc:
            raise ValueError(f"Invalid YAML: {exc}") from exc
    else:
        raise ValueError("Unsupported config format. Use .json, .yml, or .yaml.")

    devices = data.get("devices") if isinstance(data, dict) else None
    if not isinstance(devices, dict) or not devices:
        raise ValueError("Config must contain a non-empty 'devices' mapping.")

    for alias, device_id in devices.items():
        if not isinstance(alias, str) or not alias.strip():
            raise ValueError("Device aliases must be non-empty strings.")
        if not isinstance(device_id, str) or not device_id.strip():
            raise ValueError(
                f"Device id for alias '{alias}' must be a non-empty string."
            )

    return Config(devices=devices)
