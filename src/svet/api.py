from __future__ import annotations

import json
import ssl
from urllib import error, request

try:
    import certifi
except ImportError:
    certifi = None


API_BASE_URL = "https://api.iot.yandex.net/v1.0"


class YandexIoTClient:
    def __init__(self, token: str) -> None:
        self._token = token
        cafile = certifi.where() if certifi else None
        self._ssl_context = ssl.create_default_context(cafile=cafile)

    def set_on_off(self, device_id: str, value: bool) -> None:
        self._send_action(device_id, "on_off", "on", value)

    def set_brightness(self, device_id: str, value: int) -> None:
        self._send_action(device_id, "range", "brightness", value)

    def _send_action(
        self, device_id: str, capability: str, instance: str, value: bool | int
    ) -> None:
        action = {
            "type": f"devices.capabilities.{capability}",
            "state": {"instance": instance, "value": value},
        }
        req = request.Request(
            f"{API_BASE_URL}/devices/{device_id}/actions",
            data=json.dumps({"actions": [action]}).encode("utf-8"),
            method="POST",
            headers={
                "Authorization": f"Bearer {self._token}",
                "Content-Type": "application/json",
            },
        )
        try:
            with request.urlopen(
                req, timeout=15, context=self._ssl_context
            ) as response:
                response.read()
        except error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Yandex API returned {exc.code}: {detail}") from exc
        except error.URLError as exc:
            reason = exc.reason
            if isinstance(
                reason, ssl.SSLCertVerificationError
            ) or "CERTIFICATE_VERIFY_FAILED" in str(reason):
                raise RuntimeError(
                    "TLS certificate verification failed. Install certifi with "
                    "'python3 -m pip install certifi' and reinstall svet, or use a "
                    "Python distribution with working CA certificates."
                ) from exc
            raise RuntimeError(f"Failed to reach Yandex API: {reason}") from exc
