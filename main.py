import argparse
import signal
import sys
import threading
import traceback
from types import SimpleNamespace

from src.dashboard.presets import build_dashboard_from_config, load_preset

DEFAULT_WIDTH = 800
DEFAULT_HEIGHT = 480


def _create_handler(debug: bool):
    if debug:
        return SimpleNamespace(width=DEFAULT_WIDTH, height=DEFAULT_HEIGHT)
    import betterepd7in5

    return betterepd7in5.EPD(betterepd7in5.RaspberryPi())


def main(
    handler,
    preset="presets/default.yaml",
    debug=None,
    stop_event=None,
    config=None,
):
    config = load_preset(preset) if config is None else config
    dashboard, update_interval = build_dashboard_from_config(
        handler, config, debug=debug
    )
    stop_event = stop_event or threading.Event()

    if stop_event.is_set():
        return

    dashboard.init_all(stop_event=stop_event)
    while not stop_event.wait(update_interval):
        dashboard.update(stop_event=stop_event)


def cli():
    parser = argparse.ArgumentParser(description="Run the e-ink dashboard.")
    parser.add_argument(
        "preset",
        nargs="?",
        default="presets/default.yaml",
        help="Preset name in presets/ or path to a YAML preset file.",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        default=None,
        help="Override debug mode to save frames to debug.png.",
    )
    args = parser.parse_args()

    stop_event = threading.Event()

    def _handle_sigterm(_signum, _frame):
        stop_event.set()

    signal.signal(signal.SIGTERM, _handle_sigterm)

    handler = None
    try:
        config = load_preset(args.preset)
        dashboard_cfg = config.get("dashboard") or {}
        effective_debug = (
            dashboard_cfg.get("debug", False)
            if args.debug is None
            else args.debug
        )
        handler = _create_handler(effective_debug)
        main(
            handler,
            preset=args.preset,
            debug=args.debug,
            stop_event=stop_event,
            config=config,
        )
        if stop_event.is_set():
            print("Stopping...")
    except KeyboardInterrupt:
        print("Stopping...")
    except Exception:
        traceback.print_exc()
        print("Exiting...")
        sys.exit(1)
    finally:
        epdcfg = getattr(handler, "epdcfg", None)
        if epdcfg is not None:
            try:
                epdcfg.module_exit()
            except Exception:
                pass


if __name__ == '__main__':
    cli()
