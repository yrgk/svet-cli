from __future__ import annotations

import colorsys
import json
import ssl
from dataclasses import dataclass
from urllib import error, request
from urllib.parse import quote

try:
    import certifi
except ImportError:
    certifi = None


API_BASE_URL = "https://api.iot.yandex.net/v1.0"


@dataclass
class Device:
    id: str
    name: str
    room: str = ""
    offline: bool = False
    on: bool | None = None
    brightness: float | None = None
    temperature: int | None = None
    temperature_range: tuple[int, int] | None = None
    color_model: str | None = None
    rgb: int | None = None
    scenes: tuple[str, ...] = ()
    scene: str | None = None

    @classmethod
    def from_api(cls, data: dict, room: str = "") -> Device:
        if not data.get("id"):
            raise RuntimeError("В ответе Яндекса нет ID устройства.")
        device = cls(data["id"], data.get("name") or data["id"], room)
        device.offline = data.get("state") == "offline"
        for capability in data.get("capabilities") or []:
            kind = capability.get("type")
            params = capability.get("parameters") or {}
            state = capability.get("state") or {}
            instance, value = state.get("instance"), state.get("value")
            if (
                kind == "devices.capabilities.on_off"
                and instance == "on"
                and isinstance(value, bool)
            ):
                device.on = value
            elif kind == "devices.capabilities.range" and instance == "brightness":
                device.brightness = value
            elif kind == "devices.capabilities.color_setting":
                device.color_model = params.get("color_model")
                presets = params.get("color_scene") or {}
                device.scenes = tuple(
                    scene["id"]
                    for scene in presets.get("scenes", [])
                    if scene.get("id")
                )
                limits = params.get("temperature_k")
                if isinstance(limits, dict):
                    device.temperature_range = (
                        limits.get("min", 2000),
                        limits.get("max", 9000),
                    )
                if instance == "temperature_k":
                    device.temperature = value
                elif instance == "scene":
                    device.scene = value
                elif instance == "rgb":
                    device.rgb = value
                elif instance == "hsv" and value:
                    rgb = colorsys.hsv_to_rgb(
                        value["h"] / 360, value["s"] / 100, value["v"] / 100
                    )
                    device.rgb = int.from_bytes(
                        bytes(round(c * 255) for c in rgb), "big"
                    )
        return device


class YandexIoTClient:
    def __init__(self, token: str) -> None:
        self._token = token
        cafile = certifi.where() if certifi else None
        self._ssl_context = ssl.create_default_context(cafile=cafile)

    def list_devices(self) -> list[Device]:
        info = self._request("user/info")
        rooms = {room["id"]: room["name"] for room in info.get("rooms", [])}
        return [
            Device.from_api(item, rooms.get(item.get("room"), ""))
            for item in info.get("devices", [])
        ]

    def get_device(self, device_id: str) -> Device:
        data = self._request(f"devices/{quote(device_id, safe='')}")
        if data.get("id") != device_id:
            raise RuntimeError("В ответе Яндекса не совпадает ID устройства.")
        return Device.from_api(data)

    def set_on_off(self, device_id: str, value: bool) -> None:
        self._send_action(device_id, "on_off", "on", value)

    def set_brightness(
        self, device_id: str, value: int, *, relative: bool = False
    ) -> None:
        self._send_action(device_id, "range", "brightness", value, relative=relative)

    def set_temperature(self, device: Device, kelvin: int) -> None:
        if not device.temperature_range:
            raise ValueError("Устройство не поддерживает настройку температуры света.")
        low, high = device.temperature_range
        if not low <= kelvin <= high:
            raise ValueError(
                f"Допустимая температура для «{device.name}» — {low}–{high} К."
            )
        self._send_action(device.id, "color_setting", "temperature_k", kelvin)

    def set_scene(self, device: Device, scene: str) -> None:
        if scene not in device.scenes:
            raise ValueError("Устройство не поддерживает эту сцену.")
        self._send_action(device.id, "color_setting", "scene", scene)

    def set_color(self, device: Device, rgb: int) -> None:
        if device.color_model == "rgb":
            self._send_action(device.id, "color_setting", "rgb", rgb)
        elif device.color_model == "hsv":
            r, g, b = rgb.to_bytes(3, "big")
            h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
            hsv = {"h": round(h * 360), "s": round(s * 100), "v": round(v * 100)}
            self._send_action(device.id, "color_setting", "hsv", hsv)
        else:
            raise ValueError("Устройство не поддерживает настройку цвета.")

    def _send_action(
        self,
        device_id: str,
        capability: str,
        instance: str,
        value: bool | int | str | dict,
        *,
        relative: bool = False,
    ) -> None:
        state = {"instance": instance, "value": value}
        if relative:
            state["relative"] = True
        action = {"type": f"devices.capabilities.{capability}", "state": state}
        payload = {"devices": [{"id": device_id, "actions": [action]}]}
        response = self._request("devices/actions", payload)
        # A device may reject the action even on HTTP 200.
        devices = response.get("devices") or []
        if len(devices) != 1 or devices[0].get("id") != device_id:
            raise RuntimeError("Яндекс не подтвердил выполнение команды.")
        for item in devices[0].get("capabilities") or []:
            state = item.get("state") or {}
            if item.get("type") == action["type"] and state.get("instance") == instance:
                result = state.get("action_result") or {}
                if result.get("status") == "DONE":
                    return
                raise RuntimeError(
                    result.get("error_message")
                    or result.get("error_code")
                    or "Команда отклонена."
                )
        raise RuntimeError("Яндекс не подтвердил выполнение команды.")

    def _request(self, path: str, payload: dict | None = None) -> dict:
        req = request.Request(
            f"{API_BASE_URL}/{path}",
            data=json.dumps(payload).encode() if payload is not None else None,
            headers={
                "Authorization": f"Bearer {self._token}",
                "Content-Type": "application/json",
            },
        )
        try:
            with request.urlopen(
                req, timeout=15, context=self._ssl_context
            ) as response:
                data = json.load(response)
        except error.HTTPError as exc:
            with exc:
                detail = exc.read().decode("utf-8", errors="replace")
            try:
                detail = json.loads(detail).get("message") or detail
            except (ValueError, AttributeError):
                pass
            raise RuntimeError(
                f"Яндекс API ({exc.code}) — {detail or exc.reason}"
            ) from exc
        except error.URLError as exc:
            reason = exc.reason
            if isinstance(
                reason, ssl.SSLCertVerificationError
            ) or "CERTIFICATE_VERIFY_FAILED" in str(reason):
                raise RuntimeError(
                    "Не удалось проверить сертификат Яндекса. Обновите certifi."
                ) from exc
            raise RuntimeError(f"Не удалось подключиться к Яндексу — {reason}") from exc
        except json.JSONDecodeError as exc:
            raise RuntimeError("Яндекс вернул некорректный JSON.") from exc

        if not isinstance(data, dict) or "status" not in data:
            raise RuntimeError("Некорректный ответ API Яндекса.")
        if data.get("status") != "ok":
            raise RuntimeError(data.get("message") or "Ошибка API Яндекса.")
        return data
