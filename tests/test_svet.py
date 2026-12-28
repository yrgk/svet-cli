from __future__ import annotations

import json
import os
import unittest
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from io import BytesIO, StringIO
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from svet.api import Device
from svet.cli import main
from svet.config import default_config_path, load_config
from svet.output import display_width
from svet.palette import palette


class SvetTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        environment = patch.dict(
            os.environ, HOME=directory.name, YANDEX_IOT_TOKEN="test"
        )
        environment.start()
        self.addCleanup(environment.stop)
        self.path = default_config_path()
        self.path.parent.mkdir(parents=True)
        self.path.write_text('{"devices":{"desk":"id1"}}')
        self.lamp = {
            "id": "id1",
            "name": "Лампа",
            "room": "r1",
            "state": "online",
            "capabilities": [
                {
                    "type": "devices.capabilities.on_off",
                    "state": {"instance": "on", "value": False},
                },
                {
                    "type": "devices.capabilities.range",
                    "state": {"instance": "brightness", "value": 45},
                },
                {
                    "type": "devices.capabilities.color_setting",
                    "parameters": {
                        "temperature_k": {"min": 2200, "max": 6500},
                        "color_model": "hsv",
                    },
                    "state": {"instance": "temperature_k", "value": 2800},
                },
            ],
        }
        self.floor = {"id": "id2", "name": "Торшер"}
        self.results = {}
        network = patch("svet.api.request.urlopen", side_effect=self.respond)
        self.urlopen = network.start()
        self.addCleanup(network.stop)

    def respond(self, request, **kwargs):
        self.assertEqual(request.get_header("Authorization"), "Bearer test")
        if request.get_method() == "GET":
            if request.full_url == "https://api.iot.yandex.net/v1.0/user/info":
                data = {
                    "devices": [self.floor, self.lamp],
                    "rooms": [{"id": "r1", "name": "Кабинет"}],
                }
            else:
                self.assertEqual(
                    request.full_url, "https://api.iot.yandex.net/v1.0/devices/id1"
                )
                data = self.lamp
        else:
            self.assertEqual(request.get_method(), "POST")
            self.assertEqual(
                request.full_url, "https://api.iot.yandex.net/v1.0/devices/actions"
            )
            data = {"devices": []}
            for device in reversed(json.loads(request.data)["devices"]):
                confirmations = []
                for action in reversed(device["actions"]):
                    instance = action["state"]["instance"]
                    result = self.results.get(
                        (device["id"], instance), {"status": "DONE"}
                    )
                    if result is None:
                        continue
                    confirmations.append(
                        {
                            "type": action["type"],
                            "state": {
                                "instance": instance,
                                "action_result": result,
                            },
                        }
                    )
                data["devices"].append(
                    {"id": device["id"], "capabilities": confirmations}
                )
        return BytesIO(json.dumps({"status": "ok", **data}).encode())

    def cli(self, *args, code=0):
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            self.assertEqual(main(list(args)), code, err.getvalue())
        if code:
            self.assertNotIn("✓", out.getvalue())
            return err.getvalue()
        self.assertEqual(err.getvalue(), "")
        self.assertNotIn("\033", out.getvalue())
        return out.getvalue()

    def test_commands(self):
        cases = [
            (["on"], "on_off", "on", True),
            (["off"], "on_off", "on", False),
            (["toggle"], "on_off", "on", True),
            (["bri", "50"], "range", "brightness", 50),
            (["bri", "+10"], "range", "brightness", 10),
            (["bri", "-15"], "range", "brightness", -15),
            (["temp", "3000"], "color_setting", "temperature_k", 3000),
            (
                ["color", "#ff5500"],
                "color_setting",
                "hsv",
                {"h": 20, "s": 100, "v": 100},
            ),
        ]
        for args, kind, instance, value in cases:
            with self.subTest(args=args):
                self.cli(args[0], "desk", *args[1:])
                (device,) = json.loads(self.urlopen.call_args.args[0].data)["devices"]
                self.assertEqual(device["id"], "id1")
                (action,) = device["actions"]
                state = {"instance": instance, "value": value}
                if args[0] == "bri" and args[1].startswith(("+", "-")):
                    state["relative"] = True
                self.assertEqual(
                    action, {"type": f"devices.capabilities.{kind}", "state": state}
                )

    def test_set_different_settings_in_one_post(self):
        self.cli("add", "floor", "id2")
        output = self.cli(
            "set",
            "desk",
            "--on",
            "--brightness",
            "50",
            "--temp",
            "3000",
            "--next",
            "floor",
            "--off",
        )
        self.assertIn("desk  ·  включено · яркость 50% · 3000 К", output)
        self.assertIn("floor  ·  выключено", output)
        get, post = [call.args[0] for call in self.urlopen.call_args_list]
        self.assertEqual(get.get_method(), "GET")
        desk, floor = json.loads(post.data)["devices"]
        self.assertEqual(desk["id"], "id1")
        self.assertEqual(
            [item["state"] for item in desk["actions"]],
            [
                {"instance": "on", "value": True},
                {"instance": "brightness", "value": 50},
                {"instance": "temperature_k", "value": 3000},
            ],
        )
        self.assertEqual(
            floor,
            {
                "id": "id2",
                "actions": [
                    {
                        "type": "devices.capabilities.on_off",
                        "state": {"instance": "on", "value": False},
                    }
                ],
            },
        )

    def test_set_shared_settings_without_read(self):
        self.cli("set", "desk", "id2", "--on", "--bri", "-10")
        self.urlopen.assert_called_once()
        devices = json.loads(self.urlopen.call_args.args[0].data)["devices"]
        self.assertEqual([device["id"] for device in devices], ["id1", "id2"])
        for device in devices:
            power, brightness = device["actions"]
            self.assertEqual(power["state"], {"instance": "on", "value": True})
            self.assertEqual(
                brightness["state"],
                {"instance": "brightness", "value": -10, "relative": True},
            )

    def test_set_color_uses_each_lamps_model(self):
        self.floor["capabilities"] = [
            {
                "type": "devices.capabilities.color_setting",
                "parameters": {"color_model": "rgb"},
            }
        ]
        self.cli("set", "desk", "id2", "--color", "#ff5500")
        get, post = [call.args[0] for call in self.urlopen.call_args_list]
        self.assertTrue(get.full_url.endswith("/user/info"))
        desk, floor = json.loads(post.data)["devices"]
        self.assertEqual(
            desk["actions"][0]["state"],
            {"instance": "hsv", "value": {"h": 20, "s": 100, "v": 100}},
        )
        self.assertEqual(
            floor["actions"][0]["state"], {"instance": "rgb", "value": 0xFF5500}
        )

    def test_set_scene(self):
        self.lamp["capabilities"][2]["parameters"]["color_scene"] = {
            "scenes": [{"id": "ocean"}]
        }
        self.cli("set", "desk", "--scene", "ocean", "--brightness", "0")
        device = json.loads(self.urlopen.call_args.args[0].data)["devices"][0]
        self.assertEqual(
            [item["state"] for item in device["actions"]],
            [
                {"instance": "brightness", "value": 0},
                {"instance": "scene", "value": "ocean"},
            ],
        )

    def test_set_validates_every_group_before_sending(self):
        for args in [
            [],
            ["--brightness", "101"],
            ["--temp", "0"],
            ["--color", "red"],
            ["--on", "--next", "id1", "--off"],
            ["--on", "--next", "id2"],
        ]:
            with self.subTest(args=args):
                self.cli("set", "desk", *args, code=1)
        for args in [
            ["--on", "--off"],
            ["--temp", "3000", "--color", "abcdef"],
            ["--scene", "ocean", "--temp", "3000"],
            ["--off", "--next"],
        ]:
            with (
                self.subTest(args=args),
                redirect_stderr(StringIO()),
                self.assertRaises(SystemExit) as exc,
            ):
                main(["set", "desk", *args])
            self.assertEqual(exc.exception.code, 2)
        self.urlopen.assert_not_called()
        self.cli("set", "desk", "id2", "--on", "--temp", "3000", code=1)
        self.cli("set", "id2", "--off", "--next", "desk", "--scene", "unknown", code=1)
        self.assertEqual(
            [call.args[0].get_method() for call in self.urlopen.call_args_list],
            ["GET", "GET"],
        )

    def test_set_partial_failure_and_missing_confirmation(self):
        self.results = {
            ("id1", "brightness"): {"status": "ERROR", "error_code": "INVALID_VALUE"},
            ("id2", "on"): None,
        }
        error = self.cli("set", "desk", "id2", "--on", "--brightness", "50", code=1)
        self.assertIn("id1 · brightness — INVALID_VALUE", error)
        self.assertIn("id2 · on — Яндекс не подтвердил", error)
        self.urlopen.assert_called_once()

    def test_rgb_and_raw_id_without_config(self):
        self.path.unlink()
        self.lamp["capabilities"][2]["parameters"]["color_model"] = "rgb"
        self.cli("color", "id1", "00ff00")
        action = json.loads(self.urlopen.call_args.args[0].data)["devices"][0][
            "actions"
        ][0]
        self.assertEqual(action["state"], {"instance": "rgb", "value": 65280})

    @patch.dict(os.environ, COLUMNS="120")
    def test_left_aligned_list(self):
        lines = self.cli("list", "--id").splitlines()
        header, lamp, floor = lines[2], lines[4], lines[5]
        for label, value in [
            ("Устройство", "Лампа"),
            ("Псевдоним", "desk"),
            ("Яркость", "45%"),
        ]:
            self.assertEqual(lamp.index(value), header.index(label))
        self.assertEqual(lamp.index("id1"), header.index("ID"))
        self.assertEqual(floor.index("id2"), header.index("ID"))
        self.assertEqual(display_width("\033[1m💡\033[0m"), 2)

    @patch.dict(os.environ, COLUMNS="58")
    def test_narrow_list(self):
        lines = self.cli("list", "--id").splitlines()
        self.assertIn("id1", [line.strip() for line in lines])
        self.assertTrue(all(display_width(line) <= 58 for line in lines))

    def test_status_and_list(self):
        self.lamp["name"] = "лампа"
        output = self.cli("list")
        self.assertLess(output.index("лампа"), output.index("Торшер"))
        for text in ["ID", "id1", "id2"]:
            self.assertNotIn(text, output)
        for text in ["Кабинет", "desk"]:
            self.assertIn(text, output)
        self.urlopen.assert_called_once()
        output = self.cli("status", "desk")
        for text in ["выключено", "45%", "2800 К"]:
            self.assertIn(text, output)
        self.lamp["capabilities"][2]["state"] = {
            "instance": "hsv",
            "value": {"h": 20, "s": 100, "v": 100},
        }
        self.assertIn("#FF5500", self.cli("status", "desk"))

    def test_unavailable_state_prevents_toggle(self):
        self.lamp["state"] = "offline"
        self.assertIn("нет связи", self.cli("status", "desk"))
        self.cli("toggle", "desk", code=1)
        self.lamp["state"] = "online"
        self.lamp["capabilities"][0]["state"] = None
        self.cli("toggle", "desk", code=1)
        self.assertTrue(
            all(
                call.args[0].get_method() == "GET"
                for call in self.urlopen.call_args_list
            )
        )

    def test_rejected_input(self):
        for command, value in [
            ("bri", "101"),
            ("bri", "-101"),
            ("color", "#xyz"),
            ("temp", "-10"),
        ]:
            self.cli(command, "desk", value, code=1)
        self.urlopen.assert_not_called()
        self.assertIn("2200", self.cli("temp", "desk", "1500", code=1))
        self.lamp["capabilities"].clear()
        self.cli("color", "desk", "abcdef", code=1)
        self.assertTrue(
            all(
                call.args[0].get_method() == "GET"
                for call in self.urlopen.call_args_list
            )
        )

    def test_errors(self):
        self.results["id1", "on"] = {
            "status": "ERROR",
            "error_code": "DEVICE_UNREACHABLE",
        }
        self.assertIn("DEVICE_UNREACHABLE", self.cli("on", "desk", code=1))
        self.urlopen.side_effect = URLError("offline")
        self.assertIn("offline", self.cli("list", code=1))
        self.urlopen.side_effect = HTTPError(
            "", 403, "", {}, BytesIO(b'{"message":"denied"}')
        )
        self.assertIn("denied", self.cli("list", code=1))

    def test_add_without_token_or_config(self):
        del os.environ["YANDEX_IOT_TOKEN"]
        self.path.unlink()
        self.path.parent.rmdir()
        self.cli("add", "lamp", "id1")
        self.cli("add", "lamp", "id2", code=1)
        self.cli("add", "bad name", "id2", code=1)
        self.assertEqual(load_config(self.path).devices, {"lamp": "id1"})
        self.urlopen.assert_not_called()

    def test_interactive_add(self):
        with patch("builtins.input", side_effect=["2", "floor"]):
            self.cli("add")
        self.assertEqual(
            load_config(self.path).devices, {"desk": "id1", "floor": "id2"}
        )
        self.urlopen.assert_called_once()

    def test_add_yaml_and_invalid_file(self):
        path = self.path.with_suffix(".yml")
        path.write_text("devices:\n  desk: id1\nextra: keep\n")
        self.cli("--config", str(path), "add", "торшер", "id2")
        self.assertEqual(load_config(path).devices, {"desk": "id1", "торшер": "id2"})
        self.assertIn("extra: keep", path.read_text())
        self.path.write_text("{")
        self.cli("add", "test", "id2", code=1)
        self.assertEqual(self.path.read_text(), "{")

    def test_alias_commands_are_local(self):
        del os.environ["YANDEX_IOT_TOKEN"]
        self.cli("add", "lamp", "id1")
        self.cli("rename", "desk", "стол")
        self.cli("rm", "lamp")
        self.assertEqual(load_config(self.path).devices, {"стол": "id1"})
        self.cli("remove", "стол")
        self.assertEqual(load_config(self.path).devices, {})
        self.urlopen.assert_not_called()
        os.environ["YANDEX_IOT_TOKEN"] = "test"
        self.cli("status", "id1")

    def test_alias_conflicts_leave_config_intact(self):
        for args in [
            ("rename", "desk", "desk"),
            ("rename", "desk", "bad name"),
            ("rename", "missing", "new"),
            ("remove", "id1"),
        ]:
            original = self.path.read_bytes()
            self.cli(*args, code=1)
            self.assertEqual(self.path.read_bytes(), original)
        self.urlopen.assert_not_called()

    def test_yaml_rename_and_remove(self):
        path = self.path.with_suffix(".yaml")
        path.write_text("devices: {a: id1, b: id2}\nextra: keep\n")
        args = ["--config", str(path)]
        self.cli(*args, "rename", "a", "b", code=1)
        self.cli(*args, "rename", "a", "1")
        self.cli(*args, "remove", "b")
        self.assertEqual(load_config(path).devices, {"1": "id1"})
        self.assertIn("extra: keep", path.read_text())
        self.assertEqual(load_config(self.path).devices, {"desk": "id1"})

    def test_palette_uses_device_capabilities(self):
        color = self.lamp["capabilities"][2]
        color["parameters"] = {
            "color_scene": {"scenes": [{"id": "ocean"}, {"id": "new-theme"}]}
        }
        color["state"] = {"instance": "scene", "value": "ocean"}
        groups = palette(Device.from_api(self.lamp))
        self.assertEqual(list(groups), ["Сцены"])
        self.assertEqual([p.value for p in groups["Сцены"]], ["ocean", "new-theme"])
        self.assertIn("Океан", self.cli("status", "desk"))
        self.cli("color", "desk", code=1)
        self.assertEqual(self.urlopen.call_count, 2)

    @unittest.skipUnless(os.name == "posix", "Interactive terminal")
    @patch.dict(os.environ, TERM="xterm-256color", COLUMNS="80", LINES="24")
    def test_picker_navigation(self):
        import termios
        import tty

        params = self.lamp["capabilities"][2]["parameters"]
        params["color_scene"] = {"scenes": [{"id": "candle"}, {"id": "ocean"}]}
        cases = [
            (b"\x1b[B\r", {"instance": "scene", "value": "ocean"}),
            (b"\x1b[C\r", {"instance": "temperature_k", "value": 2700}),
            (
                b"\x1b[D\x1b[B\r",
                {"instance": "hsv", "value": {"h": 20, "s": 100, "v": 100}},
            ),
            (b"\x1b[A\x1b", None),
        ]
        tty_setcbreak = tty.setcbreak
        for keys, expected in cases:
            with self.subTest(keys=keys):
                master, slave = os.openpty()
                self.addCleanup(os.close, master)
                self.addCleanup(os.close, slave)
                original = termios.tcgetattr(slave)
                self.urlopen.reset_mock()

                def start_input(fd, master=master, keys=keys):
                    tty_setcbreak(fd)
                    os.write(master, keys)

                with ExitStack() as stack:
                    terminal = stack.enter_context(os.fdopen(slave, "r", closefd=False))
                    stack.enter_context(patch("sys.stdin", terminal))
                    stack.enter_context(patch("tty.setcbreak", start_input))
                    out = stack.enter_context(redirect_stdout(StringIO()))
                    stack.enter_context(patch.object(out, "isatty", return_value=True))
                    self.assertEqual(main(["color", "desk"]), 0)
                # macOS may set PENDIN when restoring canonical input.
                flags = termios.ECHO | termios.ICANON | termios.ISIG
                self.assertEqual(
                    termios.tcgetattr(slave)[3] & flags, original[3] & flags
                )
                self.assertIn("Свеча", out.getvalue())
                if expected is None:
                    self.urlopen.assert_called_once()
                    self.assertIn("Отменено", out.getvalue())
                else:
                    self.assertEqual(self.urlopen.call_count, 2)
                    payload = json.loads(self.urlopen.call_args.args[0].data)
                    self.assertEqual(
                        payload["devices"][0]["actions"][0]["state"], expected
                    )
