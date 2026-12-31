# e-Ink Dashboard (CH)

A Raspberry Pi e-ink dashboard for the Waveshare 7.5" V2 display (via `betterepd7in5`), showing:

- Current time, date, and weekday
- Local weather from [Open-Meteo](https://open-meteo.com/)
- Live Swiss public transport departures from [transport.opendata.ch](https://transport.opendata.ch/)
- Automatic daily sleep mode (configurable per preset, default `00:00`–`05:00`)

## Setup

1. Install dependencies with [uv](https://docs.astral.sh/uv/). On Raspberry Pi, create the virtual environment with system site-packages (to reuse `python3-numpy` instead of building `numpy` from source):

   ```bash
   sudo apt install -y python3-numpy
   uv venv --system-site-packages
   uv pip install betterepd7in5 pillow pyyaml
   ```

2. Download the weather icons from [manifestinteractive/weather-underground-icons](https://github.com/manifestinteractive/weather-underground-icons) into `assets/weather_icons/`:

   ```bash
   git clone --depth 1 --filter=blob:none --sparse \
     https://github.com/manifestinteractive/weather-underground-icons.git /tmp/wu-icons
   cd /tmp/wu-icons && git sparse-checkout set dist/icons/black/png/256x256
   cd -
   mkdir -p assets/weather_icons
   cp /tmp/wu-icons/dist/icons/black/png/256x256/*.png assets/weather_icons/
   rm -rf /tmp/wu-icons
   ```

## Usage

Run the dashboard with `--no-sync` (otherwise `uv` attempts to sync and build `numpy` from source on Raspberry Pi):

```bash
uv run --no-sync python main.py
```

Run with a specific preset name from `presets/` or a path to any YAML file:

```bash
uv run --no-sync python main.py default
uv run --no-sync python main.py presets/my_city.yaml
```

To render to `debug.png` instead of updating the e-ink screen:

```bash
uv run --no-sync python main.py --debug
```

## Presets

Dashboard layout, fonts, sleep schedule, weather city, and transport routes are configured in YAML files inside `presets/`. See `presets/default.yaml` for a full example.
