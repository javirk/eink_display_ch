import argparse
import time
import traceback
import betterepd7in5

from src.dashboard.presets import build_dashboard_from_preset


def main(handler, preset="presets/default.yaml", debug=None):
    dashboard, update_interval = build_dashboard_from_preset(
        handler, preset, debug=debug
    )

    dashboard.init_all()
    while True:
        dashboard.update()
        time.sleep(update_interval)

    dashboard.clear()


if __name__ == '__main__':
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

    handler = betterepd7in5.EPD(betterepd7in5.RaspberryPi())
    try:
        main(handler, preset=args.preset, debug=args.debug)
    except Exception:
        traceback.print_exc()
        print("Exiting...")
