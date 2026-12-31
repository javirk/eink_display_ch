from datetime import time as dt_time, timedelta
from pathlib import Path

from PIL import Image, ImageFont
import yaml

from src.dashboard.core import Dashboard
from src.dashboard.time_section import TimeSection
from src.dashboard.transport_section import TransportSection
from src.dashboard.weather_section import WeatherSection

PRESETS_DIR = Path("presets")

SECTION_TYPES = {
    "time": TimeSection,
    "timesection": TimeSection,
    "weather": WeatherSection,
    "weathersection": WeatherSection,
    "transport": TransportSection,
    "transportsection": TransportSection,
}

TUPLE_FIELDS = ("position", "size", "text_position")


def resolve_preset_path(preset: str | Path) -> Path:
    path = Path(preset)
    if path.is_file():
        return path

    candidates = [
        PRESETS_DIR / path,
        PRESETS_DIR / f"{preset}.yaml",
        PRESETS_DIR / f"{preset}.yml",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate

    raise FileNotFoundError(f"Preset not found: {preset}")


def load_preset(preset: str | Path) -> dict:
    path = resolve_preset_path(preset)
    with path.open("r", encoding="utf-8") as file:
        data = yaml.safe_load(file)
    if not isinstance(data, dict):
        raise ValueError(f"Preset file must contain a YAML mapping: {path}")
    return data


def _parse_time(value) -> dt_time | None:
    if value is None:
        return None
    if isinstance(value, dt_time):
        return value
    if isinstance(value, str):
        return dt_time.fromisoformat(value.strip())
    raise ValueError(f"Expected time string like 'HH:MM', got {value!r}")


def _parse_timedelta(value) -> timedelta:
    if isinstance(value, timedelta):
        return value
    if isinstance(value, (int, float)):
        return timedelta(seconds=value)
    if isinstance(value, dict):
        return timedelta(**value)
    if isinstance(value, str):
        text = value.strip().lower()
        units = {"s": "seconds", "m": "minutes", "h": "hours", "d": "days"}
        if text and text[-1] in units:
            return timedelta(**{units[text[-1]]: float(text[:-1])})
        return timedelta(seconds=float(text))
    raise ValueError(f"Invalid duration: {value!r}")


def _load_fonts(fonts_config: dict) -> dict:
    fonts = {}
    for name, cfg in fonts_config.items():
        if not isinstance(cfg, dict) or "path" not in cfg or "size" not in cfg:
            raise ValueError(f"Font '{name}' must define 'path' and 'size'")
        fonts[name] = ImageFont.truetype(cfg["path"], cfg["size"])
    return fonts


def _prepare_subsections(subsections_config: dict, fonts: dict) -> dict:
    subsections = {}
    for name, raw_cfg in subsections_config.items():
        cfg = dict(raw_cfg)
        if "font" in cfg and isinstance(cfg["font"], str):
            font_name = cfg["font"]
            if font_name not in fonts:
                raise ValueError(f"Unknown font '{font_name}' in subsection '{name}'")
            cfg["font"] = fonts[font_name]

        for field in TUPLE_FIELDS:
            if field in cfg and isinstance(cfg[field], list):
                cfg[field] = tuple(cfg[field])

        subsections[name] = cfg
    return subsections


def build_dashboard_from_config(handler, config: dict, debug: bool | None = None):
    dashboard_cfg = config.get("dashboard") or {}
    fonts = _load_fonts(config.get("fonts") or {})

    background_path = dashboard_cfg.get("background")
    background = (
        Image.open(background_path).convert("L") if background_path else None
    )

    sleep_cfg = dashboard_cfg.get("sleep") or {}
    sleep_start = _parse_time(sleep_cfg.get("start"))
    sleep_end = _parse_time(sleep_cfg.get("end"))

    effective_debug = (
        dashboard_cfg.get("debug", False) if debug is None else debug
    )

    dashboard = Dashboard(
        handler,
        fonts,
        background=background,
        debug=effective_debug,
        sleep_start=sleep_start,
        sleep_end=sleep_end,
    )

    if "max_partial_refreshes" in dashboard_cfg:
        dashboard.max_partial_refreshes = dashboard_cfg["max_partial_refreshes"]

    for section_cfg in config.get("sections") or []:
        section_data = dict(section_cfg)
        section_type_name = section_data.pop("type", None)
        if not section_type_name:
            raise ValueError("Each section must define a 'type'")

        section_cls = SECTION_TYPES.get(str(section_type_name).lower())
        if section_cls is None:
            raise ValueError(f"Unknown section type: {section_type_name}")

        if "subsections" in section_data:
            section_data["subsections"] = _prepare_subsections(
                section_data["subsections"], fonts
            )

        if "refresh_interval" in section_data and section_data["refresh_interval"] is not None:
            section_data["refresh_interval"] = _parse_timedelta(
                section_data["refresh_interval"]
            )

        dashboard.add_section(section_cls, **section_data)

    update_interval_raw = dashboard_cfg.get("update_interval", 20)
    update_interval = _parse_timedelta(update_interval_raw).total_seconds()

    return dashboard, update_interval


def build_dashboard_from_preset(handler, preset: str | Path, debug: bool | None = None):
    config = load_preset(preset)
    return build_dashboard_from_config(handler, config, debug=debug)
