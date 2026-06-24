# svet

`svet` is a small Python CLI for turning Yandex IoT devices on and off, and for changing brightness.

## Setup

```bash
python3 -m pip install -e .
```

If you want to avoid installation, you can run the local wrapper from the repo root:

```bash
./svet on light
```

If you use a virtual environment, activate it first. After installation, `svet` should be available in your zsh session.

```bash
export YANDEX_IOT_TOKEN="your-token"
```

`svet` uses `certifi` for HTTPS certificate verification, which helps on macOS Python installs that do not ship with a usable system CA bundle.

## Configuration

By default, `svet` looks for `~/.config/svet/devices.json`.

Create that file with your device aliases:

```json
{
  "devices": {
    "light": "device-id-1"
  }
}
```

You can also use `~/.config/svet/devices.yml` or pass `--config` if you want a different file.

## Usage

```bash
svet on light
svet off light
svet bri light 1
```

If you prefer, you can also pass a device ID directly:

```bash
svet on device-id-1
```

## Environment

- `YANDEX_IOT_TOKEN`: OAuth token for the Yandex IoT API
