from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import json
from typing import Any, Union


@dataclass(frozen=True)
class Config:
    devices: dict[str, str]


def default_config_path() -> Path:
    config_dir = Path.home() / ".config" / "svet"
    return config_dir / "devices.json"


def load_config(path: Union[str, Path]) -> Config:
    config_path = Path(path)
    data = _load_data(config_path)
    devices = data.get("devices")
    if not isinstance(devices, dict) or not devices:
        raise ValueError("Config must contain a non-empty 'devices' mapping.")

    normalized: dict[str, str] = {}
    for alias, device_id in devices.items():
        if not isinstance(alias, str) or not alias.strip():
            raise ValueError("Device aliases must be non-empty strings.")
        if not isinstance(device_id, str) or not device_id.strip():
            raise ValueError(f"Device id for alias '{alias}' must be a non-empty string.")
        normalized[alias] = device_id

    return Config(devices=normalized)


def _load_data(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {path}")

    suffix = path.suffix.lower()
    raw = path.read_text(encoding="utf-8")

    if suffix in {".json"}:
        data = json.loads(raw)
    elif suffix in {".yml", ".yaml"}:
        try:
            import yaml  # type: ignore
        except Exception as exc:  # pragma: no cover - optional dependency path
            raise RuntimeError(
                "YAML config requires PyYAML. Install it or use JSON instead."
            ) from exc
        data = yaml.safe_load(raw)
    else:
        raise ValueError("Unsupported config format. Use .json, .yml, or .yaml.")

    if not isinstance(data, dict):
        raise ValueError("Config root must be a mapping.")
    return data
