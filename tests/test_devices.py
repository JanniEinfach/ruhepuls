"""Device names, program names and the PowerShell session."""

import sys
import unittest
from unittest import mock

import helpers  # noqa: F401 - puts the program on the search path

from ruhepuls.core import handlers, powershell, programs, protection, registry
from ruhepuls.inventory import device_tree


class FakeTree:
    """A small device tree: controller > root hub > hub > keyboard with two interfaces."""

    NODES = {
        1: ("PCI\\VEN_1022\\1", None, "", "", "USB"),
        2: ("USB\\ROOT_HUB30\\1", 1, "", "", "USB"),
        3: ("USB\\VID_2109&PID_2211\\6", 2, "USB2.0 Hub", "", "USB"),
        4: ("USB\\VID_31E3&PID_1322\\A0", 3, "Example Keyboard", "", "USB"),
        5: ("USB\\VID_31E3&PID_1322&MI_00\\7", 4, "Example Keyboard", "", "HIDClass"),
        6: ("USB\\VID_31E3&PID_1322&MI_01\\7", 4, "Example Keyboard", "", "HIDClass"),
        7: ("HID\\VID_31E3&PID_1322&MI_00\\8", 5, "", "", "Keyboard"),
        8: ("USB\\VID_1462&PID_7C56\\A0", 2, "Lights", "", "HIDClass"),
        9: ("ROOT\\NET\\0000", None, "", "Tunnel", "Net"),
        10: ("PCI\\VEN_10EC\\1", None, "Ethernet Controller", "Example GbE", "Net"),
        11: ("VMBUS\\{F912}\\1", None, "", "Virtual Input", "HIDClass"),
        12: ("HID\\VIRTUAL\\1", 11, "", "", "Mouse"),
        13: ("BTHLEDEVICE\\{1812}\\1", None, "", "Example Mouse", "HIDClass"),
        14: ("HID\\{1812}\\1", 13, "", "", "Mouse"),
    }

    def find(self, instance):
        return next((node for node, row in self.NODES.items() if row[0] == instance), None)

    def parent(self, node):
        return self.NODES[node][1]

    def children(self, node):
        return [child for child, row in self.NODES.items() if row[1] == node]

    def instance(self, node):
        return self.NODES[node][0]

    def text(self, node, name):
        place = {device_tree.REPORTED_NAME: 2, device_tree.FRIENDLY_NAME: 3, device_tree.DEVICE_CLASS: 4}[name]
        return self.NODES[node][place]


def switch(node, name, device_class):
    return {"id": f"{FakeTree.NODES[node][0]}_0", "name": name, "class": device_class, "enabled": True}


class DeviceTreeTest(unittest.TestCase):
    def setUp(self):
        switches = [
            switch(1, "Host Controller", "USB"),
            switch(3, "Generic USB Hub", "USB"),
            switch(5, "USB Input Device", "HIDClass"),
            switch(6, "USB Input Device", "HIDClass"),
            switch(8, "USB Input Device", "HIDClass"),
            switch(9, "Tunnel", "Net"),
            switch(10, "Example GbE", "Net"),
            switch(11, "Virtual Input", "HIDClass"),
            switch(13, "Example Mouse", "HIDClass"),
            {"id": "gone_0", "name": "Unplugged", "class": "USB", "enabled": True},
        ]
        self.devices = {row["name"]: row for row in device_tree.devices(switches, FakeTree())}

    def test_interfaces_become_one_device_with_its_real_name(self):
        self.assertEqual(len(self.devices["Example Keyboard"]["switches"]), 2)
        self.assertEqual(self.devices["Example Keyboard"]["kind"], "input")

    def test_only_devices_that_can_drop_out(self):
        self.assertEqual(sorted(self.devices), ["Example GbE", "Example Keyboard", "Example Mouse", "USB2.0 Hub"])

    def test_hub_knows_what_hangs_on_it(self):
        self.assertEqual(self.devices["USB2.0 Hub"]["attached"], ["Example Keyboard"])


class ProgramTest(unittest.TestCase):
    def test_running_programs(self):
        self.assertIn(sys.executable.lower(), [path.lower() for path in programs.running()])
        self.assertTrue(all(name.lower().endswith(".exe") for name in programs.with_window() if "." in name))

    def test_path_of_a_command(self):
        for command, path in (
            ('"C:\\Program Files\\A\\a.exe" --silent', "C:\\Program Files\\A\\a.exe"),
            ("C:\\Program Files\\A\\a.exe -x", "C:\\Program Files\\A\\a.exe"),
            ("rundll32.exe shell32.dll", "rundll32.exe"),
            ("C:\\x.lnk", ""),
        ):
            self.assertEqual(programs.program_path(command), path)

    def test_title_comes_from_the_file(self):
        self.assertEqual(programs.program_title(sys.executable.replace("pythonw", "python")), "")  # a carrier
        self.assertTrue(programs.program_title(r"C:\Windows\explorer.exe"))
        self.assertEqual(programs.file_texts(r"C:\Windows\win.ini", {"about": "FileDescription"}), {})
        self.assertEqual(programs.program_title(r"C:\no\such.exe"), "")


class ProtectionTest(unittest.TestCase):
    def test_states(self):
        cases = (
            ({"RPSessionInterval": 1}, {"enabled": True, "blocked": False, "services_ready": True}),
            ({"DisableSR": 1}, {"enabled": False, "blocked": True, "services_ready": True}),
            ({"Start": 4}, {"enabled": False, "blocked": False, "services_ready": False}),
        )
        for values, expected in cases:
            read = mock.Mock(side_effect=lambda _root, _path, name, fallback=None, v=values: v.get(name, fallback))
            with mock.patch.object(registry, "value", read):
                self.assertEqual(protection.state(), expected)


class SessionTest(unittest.TestCase):
    """The real script, but only with orders that read or fail."""

    def setUp(self):
        self.session = powershell.Session("device.ps1", idle=30)
        self.addCleanup(self.session.close)

    def test_answers_several_orders_in_one_go(self):
        self.assertIn(
            self.session.ask({"action": "tcp-get"})["value"],
            ("Normal", "Disabled", "Restricted", "HighlyRestricted", "Experimental"),
        )
        first = self.session.process
        self.assertEqual(self.session.ask({"action": "no such thing"}), {"error": "unknown action"})
        self.assertEqual(
            self.session.ask({"action": "nic-get", "id": "{none}", "name": "ä"}), {"error": "network card not found"}
        )
        self.assertIs(self.session.process, first)

    def test_starts_again_after_closing(self):
        self.session.ask({"action": "x"})
        self.session.close()
        self.assertEqual(self.session.ask({"action": "x"}), {"error": "unknown action"})

    def test_errors_reach_the_handler(self):
        with (
            mock.patch.object(powershell, "devices", self.session),
            self.assertRaisesRegex(OSError, "switch not found"),
        ):
            handlers.HANDLERS["device-power"].read({"id": "none"})

    def test_only_scripts_of_the_program(self):
        with self.assertRaises(powershell.ScriptError):
            powershell.command("..\\evil.ps1")


if __name__ == "__main__":
    unittest.main()
