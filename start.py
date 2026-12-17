"""Entry point. Without arguments the window opens, everything else goes to the command line.

Started with `python -I`, so that no foreign module from the current folder can slip in.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def main(arguments: list[str]) -> int:
    match arguments:
        case ["--helper", name, digest, data]:
            from ruhepuls.core import elevate

            return elevate.helper_main(name, digest, data)
        case ["--pulse", seconds]:
            import json

            from ruhepuls.measure import pulse

            print(json.dumps(pulse.run(float(seconds))))
            return 0
        case ["--scan-drive", drive, target]:
            from ruhepuls.storage import scan

            scan.scan(drive, Path(target), say=lambda folders: print(folders, flush=True))
            return 0
        case [] | ["--no-window"]:
            return window(show=not arguments)
    from ruhepuls import cli

    return cli.main(arguments)


def window(show: bool) -> int:
    """There is no console, so a failed start has to speak up in a box of its own."""
    try:
        from ruhepuls import server

        return server.serve(show)
    except Exception:  # noqa: BLE001 - whatever it is, the user has to hear about it
        import ctypes
        import tempfile
        import traceback

        log = Path(tempfile.gettempdir()) / "ruhepuls-start.log"
        log.write_text(traceback.format_exc(), encoding="utf-8")
        text = f"Ruhepuls could not start.\nRuhepuls konnte nicht starten.\n\n{log}"
        ctypes.windll.user32.MessageBoxW(None, text, "Ruhepuls", 0x10)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
