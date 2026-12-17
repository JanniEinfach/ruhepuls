"""State of System Restore. Creating points and switching it on is the helper's work."""

from __future__ import annotations

from typing import Any

from . import registry

RESTORE = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\SystemRestore"
POLICY = r"SOFTWARE\Policies\Microsoft\Windows NT\SystemRestore"
SERVICES = ("VSS", "swprv")
DISABLED = 4


def state() -> dict[str, Any]:
    """Can Windows create a restore point right now?"""
    policy = [registry.value("HKLM", POLICY, name) for name in ("DisableSR", "DisableConfig")]
    starts = [registry.value("HKLM", rf"SYSTEM\CurrentControlSet\Services\{name}", "Start") for name in SERVICES]
    return {
        "enabled": registry.value("HKLM", RESTORE, "RPSessionInterval", 0) == 1,
        "blocked": 1 in policy,
        "services_ready": DISABLED not in starts,
    }
