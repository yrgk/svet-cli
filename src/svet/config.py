from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory


@dataclass(frozen=True)
class Config:
    devices: dict[str, str]


def default_config_path() -> Path:
    directory = Path.home() / ".config" / "svet"
    for name in ("devices.json", "devices.yml", "devices.yaml"):
        path = directory / name
        if path.is_file():
            return path
    return directory / "devices.json"


def _is_yaml(path: Path) -> bool:
    suffix = path.suffix.lower()
    if suffix not in {".json", ".yml", ".yaml"}:
        raise ValueError("Используйте файл .json, .yml или .yaml.")
    return suffix != ".json"


def _read_document(path: Path) -> dict:
    raw = path.read_text(encoding="utf-8")
    if _is_yaml(path):
        import yaml

        try:
            data = yaml.safe_load(raw)
        except yaml.YAMLError as exc:
            raise ValueError(f"Ошибка YAML в {path} — {exc}") from exc
    else:
        data = json.loads(raw)

    devices = data.get("devices") if isinstance(data, dict) else None
    if not isinstance(devices, dict):
        raise ValueError(f"В {path} нужен словарь devices.")  # noqa: TRY004 - invalid file contents
    for alias, device_id in devices.items():
        if not isinstance(alias, str) or not alias.strip():
            raise ValueError("Имя устройства должно быть непустой строкой.")
        if not isinstance(device_id, str) or not device_id.strip():
            raise ValueError(f"Укажите ID для «{alias}» в виде непустой строки.")
    return data


def load_config(path: str | Path) -> Config:
    data = _read_document(Path(path))
    return Config(devices=data["devices"])


def _validate_alias(alias: str, devices: dict[str, str]) -> None:
    if not alias or alias.startswith("-") or not alias.isprintable() or " " in alias:
        raise ValueError("Введите имя без пробелов и без дефиса в начале.")
    if alias in devices:
        raise ValueError(f"Имя «{alias}» уже занято. Выберите другое.")


def add_device(path: Path, alias: str, device_id: str) -> None:
    if (
        not device_id
        or not device_id.isprintable()
        or any(c.isspace() for c in device_id)
    ):
        raise ValueError("Введите ID устройства без пробелов.")

    path = path.expanduser().resolve()
    data = _read_document(path) if path.exists() else {"devices": {}}
    _validate_alias(alias, data["devices"])
    data["devices"][alias] = device_id
    _write_document(path, data)


def edit_alias(path: Path, alias: str, new_alias: str | None = None) -> None:
    """Rename a local alias, or remove it when no replacement is given."""
    path = path.expanduser().resolve()
    data = _read_document(path)
    devices = data["devices"]
    if alias not in devices:
        raise ValueError(f"Псевдоним «{alias}» не найден.")
    if new_alias is None:
        del devices[alias]
    else:
        _validate_alias(new_alias, devices)
        devices[new_alias] = devices.pop(alias)
    _write_document(path, data)


def _write_document(path: Path, data: dict) -> None:
    if _is_yaml(path):
        import yaml

        content = yaml.safe_dump(data, allow_unicode=True, sort_keys=False)
    else:
        content = json.dumps(data, ensure_ascii=False, indent=2) + "\n"

    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as directory:
        temporary = Path(directory) / path.name
        temporary.touch(mode=0o600)
        temporary.write_text(content, encoding="utf-8")
        temporary.replace(path)
