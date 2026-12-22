APP_NAME = "chata"
APP_DISPLAY_NAME = "Chata"

from chata._version import __version__  # noqa: E402  (the release workflow rewrites _version.py)


def main() -> None:
    import sys

    from chata.core import launch

    if launch.run_module_if_requested(sys.argv):
        return
    if "--version" in sys.argv[1:]:
        print(f"{APP_DISPLAY_NAME} {__version__}")
        return
    from chata.app import run

    raise SystemExit(run())
