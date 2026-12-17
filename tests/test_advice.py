"""Detection, health checks and recommendations on PCs we do not own."""

import unittest
from datetime import UTC, datetime, timedelta
from unittest import mock

from helpers import FakeRegistry, pc

from ruhepuls import catalog
from ruhepuls.catalog import defaults, devices, windows
from ruhepuls.core import registry
from ruhepuls.core.model import Goal, Level, Risk
from ruhepuls.inventory import collect, profile
from ruhepuls.measure import health

EVERY_PC = ("amd_gamer", "intel_hybrid", "two_die_x3d", "office_laptop", "virtual_machine", "nothing")


def advice(machine, goal=Goal.COMPETITIVE, values=None, switches=None):
    with FakeRegistry(values):
        return {setting.id: setting for setting in catalog.build(machine, goal, switches)}


def states(machine):
    return {row["id"]: (row["state"], row["reason"]) for row in health.run(machine)}


class ProfileTest(unittest.TestCase):
    def test_processors(self):
        amd, intel, two = (pc(name)["cpu"] for name in ("amd_gamer", "intel_hybrid", "two_die_x3d"))
        self.assertEqual((amd["vendor"], amd["x3d"], amd["two_dies"], amd["hybrid"]), ("amd", True, False, False))
        self.assertEqual((intel["hybrid"], intel["performance_cores"], intel["efficiency_cores"]), (True, 8, 12))
        self.assertTrue(two["two_dies"])

    def test_memory(self):
        self.assertEqual([pc("amd_gamer")["ram"][key] for key in ("running", "rated", "channels")], [3600, 4000, 2])
        intel = pc("intel_hybrid")["ram"]
        self.assertEqual((intel["rated"], intel["rated_source"], intel["channels"]), (6000, "part", 2))
        self.assertEqual(pc("office_laptop")["ram"]["channels"], 1)
        self.assertEqual(pc("virtual_machine")["ram"], {"bytes": 4294967296, "modules": []})

    def test_support_depends_on_the_edition(self):
        for edition, caption, build, end in (
            ("Professional", "Microsoft Windows 11 Pro", 26200, "2027-10-12"),
            ("ProfessionalEducation", "Microsoft Windows 11 Pro Education", 26200, "2027-10-12"),
            ("Enterprise", "Microsoft Windows 11 Enterprise", 26200, "2028-10-10"),
            ("Education", "Microsoft Windows 11 Education", 26300, "2029-10-09"),
            ("ServerRdsh", "Microsoft Windows 11 Enterprise multi-session", 26100, "2027-10-12"),
            ("EnterpriseS", "Microsoft Windows 11 Enterprise LTSC", 26100, None),
            ("IoTEnterpriseS", "Microsoft Windows 10 IoT Enterprise LTSC", 19045, None),
            ("ServerDatacenter", "Microsoft Windows Server 2025 Datacenter", 26100, None),
        ):
            with self.subTest(edition=edition):
                system = {"caption": caption, "build": build, "edition": edition, "release": "x", "boot": None}
                self.assertEqual(profile.build({"os": system})["os"]["support_end"], end)

    def test_part_numbers(self):
        for part, speed in (
            ("F4-4000C18-16GVK", 4000),
            ("CMW16GX4M2C3200C16", 3200),
            ("BL8G36C16U4B", 3600),
            ("KF560C36BBE-16", 6000),
            ("HX432C16FB3/8", 3200),
            ("TEAMGROUP-UD4-3600", 3600),
            ("AX5U6000C3016G", 6000),
            ("PVS416G360C8K", 3600),
            ("M471A1K43CB1-CTD", None),
            ("", None),
        ):
            with self.subTest(part=part):
                self.assertEqual(profile.part_speed(part), speed)

    def test_graphics(self):
        gpu = pc("amd_gamer")["gpu"]
        self.assertEqual(
            (gpu["vendor"], gpu["kind"], gpu["series"], gpu["driver_shown"]), ("nvidia", "discrete", 30, "617.14")
        )
        self.assertTrue(gpu["rebar"])
        intel = pc("intel_hybrid")
        self.assertEqual((intel["gpu"]["series"], intel["gpu"]["rebar"], intel["hybrid_graphics"]), (40, False, True))
        self.assertEqual(pc("two_die_x3d")["gpu"]["series"], 9000)
        self.assertEqual(pc("office_laptop")["gpu"]["kind"], "integrated")
        self.assertEqual(profile.nvidia_version("odd"), None)

    def test_kind_of_pc(self):
        self.assertEqual(
            [pc(name)["form"] for name in ("amd_gamer", "office_laptop", "nothing")], ["desktop", "laptop", "unknown"]
        )
        self.assertTrue(pc("virtual_machine")["virtual"])
        self.assertFalse(pc("amd_gamer")["virtual"])

    def test_network_speed_and_screens(self):
        machine = pc("amd_gamer")
        self.assertEqual(machine["adapters"][0]["max_bps"], 1_000_000_000)
        self.assertEqual(machine["screens"][0]["name"], "Example 27")

    def test_missing_blocks_stay_missing(self):
        machine = pc("nothing")
        for key in ("os", "cpu", "ram", "gpu", "adapters", "power"):
            self.assertIsNone(machine[key], key)
        self.assertEqual(machine["errors"], {"machine": "blocked by policy"})

    def test_powershell_oddities(self):
        self.assertEqual(collect._clean({"a": {}, "b": [{"c": {}}]}), {"a": None, "b": [{"c": None}]})
        self.assertEqual(collect._shape("gpus", {"name": "x"}), [{"name": "x"}])
        self.assertEqual(collect._shape("battery", None), [])
        self.assertEqual(collect._shape("os", {"a": 1}), {"a": 1})


class HealthTest(unittest.TestCase):
    def test_every_pc_gets_an_answer(self):
        for name in EVERY_PC:
            with self.subTest(name=name):
                rows = health.run(pc(name))
                self.assertTrue(rows)
                self.assertEqual(len({row["id"] for row in rows}), len(rows))

    def test_nothing_known_means_unknown_never_good(self):
        self.assertNotIn("good", {state for state, _ in states(pc("nothing")).values()})

    def test_intel_voltage_problem(self):
        self.assertEqual(states(pc("intel_hybrid", microcode=0x122))["intel-voltage"], ("problem", "intel-old"))
        self.assertEqual(states(pc("intel_hybrid", microcode=0x12F))["intel-voltage"], ("good", "intel-fixed"))
        self.assertEqual(states(pc("intel_hybrid", microcode=None))["intel-voltage"][0], "unknown")
        self.assertNotIn("intel-voltage", states(pc("amd_gamer")))

    def test_memory_speed_depends_on_the_processor(self):
        self.assertEqual(states(pc("amd_gamer"))["memory"], ("good", "memory-zen-sweet-spot"))
        self.assertEqual(states(pc("two_die_x3d"))["memory"], ("good", "memory-zen-sweet-spot"))
        self.assertEqual(states(pc("intel_hybrid"))["memory"], ("attention", "memory-profile-off"))
        self.assertEqual(states(pc("office_laptop"))["memory-channel"][0], "attention")

    def test_graphics_findings(self):
        found = states(pc("intel_hybrid"))
        self.assertEqual((found["graphics-lanes"][0], found["graphics-rebar"][0]), ("attention", "attention"))
        basic = [{"name": "Microsoft Basic Display Adapter", "pnp": "ROOT\\BASICDISPLAY&VEN_1414", "driver": "10.0"}]
        self.assertEqual(states(pc("amd_gamer", gpus=basic))["graphics"], ("problem", "graphics-no-driver"))

    def test_windows_support(self):
        self.assertEqual(states(pc("office_laptop"))["windows"], ("problem", "windows-ended"))
        self.assertEqual(states(pc("amd_gamer"))["windows"][0], "good")

    def test_space_screens_and_cable(self):
        found = states(pc("amd_gamer"))
        self.assertEqual(found["screen-\\\\.\\DISPLAY1"], ("attention", "screen-slow"))
        self.assertEqual(found["link-Ethernet"], ("attention", "link-slow"))
        self.assertEqual(states(pc("office_laptop"))["space-C"], ("problem", "space-full"))

    def test_crashes(self):
        events = {"since": "x", "bluescreen": {"count": 2}, "sudden_off": {"count": 1}}
        found = states(pc("amd_gamer", events=events))
        self.assertEqual(found["events-bluescreen"][0], "problem")
        self.assertNotIn("events-sudden_off", found)
        self.assertEqual(states(pc("amd_gamer"))["stability"], ("good", "events-none"))


class NewFindingsTest(unittest.TestCase):
    def test_old_updates(self):
        today = datetime.now(UTC).date()
        for days, expected in ((5, False), (41, False), (42, True), (200, True)):
            latest = (today - timedelta(days=days)).isoformat()
            found = states(pc("amd_gamer", updates={"reboot": False, "latest": latest}))
            self.assertEqual("updates" in found, expected, days)

    def test_names_and_memory(self):
        system = {**pc("amd_gamer")["os"], "caption": "Microsoft Windows Server 2022 Datacenter", "release": "21H2"}
        (row,) = [row for row in health.run(pc("amd_gamer", os=system)) if row["id"] == "windows"]
        self.assertEqual(row["facts"]["name"], "Windows Server 2022 Datacenter 21H2")
        unknown = {"slots": 1, "modules": [{"bytes": 2**34, "type": 2}]}
        self.assertEqual(states(pc("amd_gamer", ram=unknown))["memory"], ("good", "memory-size"))
        soldered = {"slots": 1, "modules": [{"bytes": 2**34, "type": 35, "running_mts": 6400}]}
        self.assertEqual(states(pc("amd_gamer", ram=soldered))["memory"], ("good", "memory-soldered"))

    def test_missing_readings_are_named(self):
        reasons = {reason for state, reason in states(pc("nothing")).values() if state == "unknown"}
        self.assertIn("unreadable-windows", reasons)
        self.assertNotIn("unreadable", reasons)


class CatalogTest(unittest.TestCase):
    def test_works_for_every_pc_and_goal(self):
        for name in EVERY_PC:
            for goal in Goal:
                with self.subTest(name=name, goal=goal):
                    found = advice(pc(name), goal)
                    self.assertIn("game-mode", found)

    def test_wrong_refresh_rate_is_recommended(self):
        setting = advice(pc("amd_gamer"))["refresh-rate@\\\\.\\DISPLAY1"]
        self.assertEqual(
            (setting.advice.level, setting.risk, setting.steps[0].after), (Level.RECOMMENDED, Risk.SAFE, 165)
        )

    def test_gpu_scheduling_follows_driver_and_card(self):
        self.assertEqual(advice(pc("amd_gamer"))["gpu-scheduling"].advice.reason, "scheduling-measure")
        self.assertEqual(advice(pc("intel_hybrid"))["gpu-scheduling"].advice.level, Level.RECOMMENDED)
        self.assertEqual(advice(pc("two_die_x3d"))["gpu-scheduling"].advice.level, Level.OK)
        self.assertEqual(advice(pc("office_laptop"))["gpu-scheduling"].advice.level, Level.UNSUPPORTED)
        self.assertNotIn("gpu-scheduling", advice(pc("virtual_machine")))
        waiting = {("HKLM", windows.GRAPHICS, "HwSchMode"): registry.dword(2)}
        self.assertEqual(advice(pc("amd_gamer"), values=waiting)["gpu-scheduling"].advice.reason, "scheduling-waiting")

    def test_two_die_processors_need_the_balanced_plan(self):
        found = advice(pc("two_die_x3d"))
        self.assertEqual(found["plan-balanced"].advice.reason, "plan-two-dies")
        self.assertNotIn("plan-high", found)
        off = {("HKCU", windows.GAMEBAR, "AutoGameModeEnabled"): registry.dword(0)}
        self.assertEqual(advice(pc("two_die_x3d"), values=off)["game-mode"].advice.reason, "game-mode-two-dies")

    def test_laptops_keep_their_power_saving(self):
        laptop = pc("office_laptop", power=pc("amd_gamer")["power"])
        self.assertFalse({"plan-high", "link-power", "usb-suspend"} & set(advice(laptop)))

    def test_network_card(self):
        found = advice(pc("amd_gamer"))
        names = {key.split("@")[0]: setting for key, setting in found.items() if key.startswith("nic-")}
        self.assertEqual(set(names), {"nic-rss", "nic-offload", "nic-energy", "nic-moderation", "nic-defaults"})
        self.assertEqual(names["nic-offload"].steps[0].after, "1")
        self.assertNotIn("Wake on Magic Packet", names["nic-defaults"].facts["list"])
        self.assertTrue(all(setting.risk == Risk.ADVANCED for setting in names.values()))
        self.assertNotIn("nic-moderation", " ".join(advice(pc("amd_gamer"), Goal.EVERYDAY)))

    def test_device_power_is_offered_per_device(self):
        def device(name, kind, states, attached=()):
            switches = [{"id": f"{name}_{index}", "enabled": state} for index, state in enumerate(states)]
            return {"id": name, "name": name, "kind": kind, "switches": switches, "attached": list(attached)}

        found = advice(
            pc("amd_gamer"),
            switches=[
                device("Hub", "usb", [True], ["Mouse"]),
                device("Card", "net", [False]),
                device("Keyboard", "input", [True, False, True]),
            ],
        )
        rows = {key.split("@")[1]: row for key, row in found.items() if key.startswith("device-power")}
        self.assertEqual(sorted(rows), ["Hub", "Keyboard"])
        self.assertEqual([step.target["id"] for step in rows["Keyboard"].steps], ["Keyboard_0", "Keyboard_2"])
        self.assertEqual((rows["Hub"].advice.reason, rows["Hub"].facts["attached"]), ("device-power-hub", "Mouse"))

    def test_preference_text_keeps_the_rest(self):
        self.assertEqual(windows.preference_text("A=1;B=0;", "B", 1), "A=1;B=1;")
        self.assertEqual(windows.preference_text("", "B", 1), "B=1;")

    def test_nothing_risky_is_ever_recommended_blindly(self):
        for name in EVERY_PC:
            for setting in advice(pc(name)).values():
                if setting.risk == Risk.EXPERIMENTAL:
                    self.assertNotEqual(setting.advice.level, Level.RECOMMENDED, setting.id)


class DefaultsTest(unittest.TestCase):
    def found(self, *pairs):
        values = {}
        for entry in defaults.entries():
            for value in entry.get("values", []):
                for name, state in pairs:
                    if value["name"] == name:
                        values[(value["root"], value["path"], name)] = state
        return {key: row for key, row in advice(pc("amd_gamer"), values=values).items() if key.startswith("default-")}

    def test_clean_windows_shows_nothing(self):
        clean = self.found(
            ("SystemResponsiveness", registry.dword(20)),
            ("NetworkThrottlingIndex", registry.dword(10)),
            ("Win32PrioritySeparation", registry.dword(2)),
            ("EnablePrefetcher", registry.dword(3)),
            ("PagingFiles", {"type": "multi", "data": ["?:\\pagefile.sys"]}),
            ("EnableLUA", registry.dword(1)),
        )
        self.assertEqual(clean, {})

    def test_security_is_only_ever_switched_back_on(self):
        found = self.found(
            ("FeatureSettingsOverride", registry.dword(3)), ("FeatureSettingsOverrideMask", registry.dword(3))
        )
        setting = found["default-cpu-mitigations"]
        self.assertEqual([step.after for step in setting.steps], [{"absent": True}] * 2)
        self.assertTrue(setting.security)
        self.assertEqual(setting.advice.level, Level.RECOMMENDED)
        harmless = self.found(
            ("FeatureSettingsOverride", registry.dword(72)), ("FeatureSettingsOverrideMask", registry.dword(3))
        )
        self.assertNotIn("default-cpu-mitigations", harmless)

    def test_virtual_machines_have_no_hardware_to_tune(self):
        card = pc("amd_gamer")["adapters"]
        device = {"id": "X", "name": "x", "kind": "net", "switches": [{"id": "X", "enabled": True}], "attached": []}
        guest = {**pc("virtual_machine"), "adapters": card, "power": pc("amd_gamer")["power"], "form": "desktop"}
        found = " ".join(advice(guest, switches=[device]))
        for name in ("nic-", "device-power", "plan-", "usb-suspend", "link-power", "fast-startup"):
            self.assertNotIn(name, found)
        self.assertIn("game-mode", found)

    def test_server_editions_start_other_services(self):
        values = {("HKLM", r"SYSTEM\CurrentControlSet\Services\WSearch", "Start"): registry.dword(4)}
        self.assertIn("default-search-index", advice(pc("amd_gamer"), values=values))
        system = {**pc("amd_gamer")["os"], "caption": "Microsoft Windows Server 2025 Datacenter"}
        self.assertNotIn("default-search-index", advice(pc("amd_gamer", os=system), values=values))

    def test_flags(self):
        for state, flag, expected in (
            ({"absent": True}, {"present": True}, False),
            (registry.dword(0), {"present": True}, True),
            ({"type": "multi", "data": [""]}, {"empty": True}, True),
            ({"type": "binary", "data": "2" * 48}, {"pattern": "^2{16,}$"}, True),
            ({"type": "binary", "data": "00" * 24}, {"pattern": "^2{16,}$"}, False),
        ):
            with self.subTest(flag=flag):
                self.assertEqual(defaults.deviates(state, flag), expected)

    def test_tcp_window(self):
        slow = pc("amd_gamer", tcp={"autotuning": "Disabled"})
        self.assertEqual(advice(slow)["default-tcp-window"].steps[0].after, "Normal")
        self.assertNotIn("default-tcp-window", advice(pc("amd_gamer")))

    def test_block_without_effect_is_called_a_leftover(self):
        for running, reason in ((0, "default-vbs-policy"), (2, "default-vbs-policy-idle")):
            machine = pc("amd_gamer", security={"vbs": running, "antivirus": []})
            self.assertEqual(defaults._reason("vbs-policy", machine), reason)

    def test_every_listed_place_may_be_written_by_the_helper(self):
        for entry in defaults.entries():
            for value in entry.get("values", []):
                if value["root"] == "HKLM":
                    self.assertTrue(catalog.allowed("registry", defaults.target(value)), value["name"])


class StartupTest(unittest.TestCase):
    def test_security_programs_are_recognised_by_whole_names(self):
        for command, expected in (
            (r"C:\Windows\System32\OneDriveSetup.exe /thfirstsetup", False),  # contains "eSet"
            (r"C:\Games\Savage\game.exe", False),  # contains "avag"
            (r"C:\Program Files\ESET\ESET Security\egui.exe", True),
            (r"C:\Program Files\AVG\Antivirus\AVGUI.exe", True),
            (r"C:\Windows\System32\SecurityHealthSystray.exe", True),
        ):
            with self.subTest(command=command):
                self.assertEqual(bool(devices.PROTECTION.search(command)), expected)

    def items(self, state):
        with (
            mock.patch.object(
                registry,
                "values",
                lambda root, path: {"Tool": "C:\\t.exe"} if (root, path) == ("HKCU", devices.RUN) else {},
            ),
            mock.patch.object(registry, "value", lambda *_args: state),
            mock.patch.object(devices, "startup_files", lambda _folder: []),
        ):
            return list(devices.startup())

    def test_switch_like_task_manager(self):
        (on,) = self.items(None)
        self.assertEqual((on.text, on.steps[0].after["data"][:2]), ("startup-off", "03"))
        (off,) = self.items("030000000000000000000000")
        self.assertEqual((off.text, off.steps[0].after["data"][:2]), ("startup-on", "02"))


if __name__ == "__main__":
    unittest.main()
