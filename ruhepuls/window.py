"""Opens the program window: Microsoft Edge without address bar and tabs.

Edge is part of Windows 10 and 11. Where it has been removed, another Chromium browser or, as a
last resort, the default browser shows the same page. The window uses a browser profile of its own,
so it shares no cookies, passwords or extensions with the normal browser.
"""

from __future__ import annotations

import os
import subprocess
import webbrowser

from .core import registry
from .core.paths import data_dir

BROWSERS = ("msedge.exe", "chrome.exe", "brave.exe", "vivaldi.exe")
APP_PATHS = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"
SIZE = "1320,880"


def find_browser() -> str | None:
    for name in BROWSERS:
        for root in ("HKLM", "HKCU"):
            path = registry.value(root, f"{APP_PATHS}\\{name}", "")
            if path and os.path.isfile(str(path).strip('"')):
                return str(path).strip('"')
    return None


def command(browser: str, address: str) -> list[str]:
    return [
        browser,
        f"--app={address}",
        f"--user-data-dir={data_dir() / 'window'}",
        f"--window-size={SIZE}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-extensions",
        "--disable-sync",
        "--disable-background-networking",
        "--disable-features=Translate,msEdgeSidebarV2,msHubApps",
    ]


def open_window(address: str) -> None:
    browser = find_browser()
    if browser:
        try:
            subprocess.Popen(command(browser, address), close_fds=True)
            return
        except OSError:
            pass
    webbrowser.open(address)
