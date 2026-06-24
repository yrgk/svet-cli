from __future__ import annotations

from dataclasses import dataclass
import json
import ssl
from urllib import error, request

try:
    import certifi
except ImportError:  # pragma: no cover - optional dependency path
    certifi = None


API_BASE_URL = "https://api.iot.yandex.net/v1.0"


@dataclass(frozen=True)
class DeviceRef:
    name: str
    device_id: str


class YandexIoTClient:
    def __init__(self, token: str) -> None:
        self._token = token
        self._ssl_context = _build_ssl_context()

    def set_on_off(self, device_id: str, value: bool) -> None:
        url = f"{API_BASE_URL}/devices/{device_id}/actions"
        payload = {
            "actions": [
                {
                    "type": "devices.capabilities.on_off",
                    "state": {
                        "instance": "on",
                        "value": value,
                    },
                }
            ]
        }
        data = json.dumps(payload).encode("utf-8")
        req = request.Request(
            url,
            data=data,
            method="POST",
            headers={
                "Authorization": f"Bearer {self._token}",
                "Content-Type": "application/json",
            },
        )
        try:
            with request.urlopen(req, timeout=15, context=self._ssl_context) as response:
                response.read()
        except error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Yandex API returned {exc.code}: {detail}") from exc
        except error.URLError as exc:
            if _is_certificate_error(exc.reason):
                raise RuntimeError(
                    "TLS certificate verification failed. Install certifi with "
                    "'python3 -m pip install certifi' and reinstall svet, or use a "
                    "Python distribution with working CA certificates."
                ) from exc
            raise RuntimeError(f"Failed to reach Yandex API: {exc.reason}") from exc

    def set_brightness(self, device_id: str, value: int) -> None:
        url = f"{API_BASE_URL}/devices/{device_id}/actions"
        payload = {
            "actions": [
                {
                    "type": "devices.capabilities.range",
                    "state": {
                        "instance": "brightness",
                        "value": value,
                    },
                }
            ]
        }
        data = json.dumps(payload).encode("utf-8")
        req = request.Request(
            url,
            data=data,
            method="POST",
            headers={
                "Authorization": f"Bearer {self._token}",
                "Content-Type": "application/json",
            },
        )
        try:
            with request.urlopen(req, timeout=15, context=self._ssl_context) as response:
                response.read()
        except error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Yandex API returned {exc.code}: {detail}") from exc
        except error.URLError as exc:
            if _is_certificate_error(exc.reason):
                raise RuntimeError(
                    "TLS certificate verification failed. Install certifi with "
                    "'python3 -m pip install certifi' and reinstall svet, or use a "
                    "Python distribution with working CA certificates."
                ) from exc
            raise RuntimeError(f"Failed to reach Yandex API: {exc.reason}") from exc


def _build_ssl_context() -> ssl.SSLContext:
    if certifi is not None:
        return ssl.create_default_context(cafile=certifi.where())
    return ssl.create_default_context()


def _is_certificate_error(reason: object) -> bool:
    return isinstance(reason, ssl.SSLCertVerificationError) or "CERTIFICATE_VERIFY_FAILED" in str(reason)
