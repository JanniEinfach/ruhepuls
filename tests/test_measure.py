"""Measurements: the arithmetic with known numbers, the real tools only briefly."""

import json
import unittest
from unittest import mock

from helpers import Folder

from ruhepuls import drivers
from ruhepuls.measure import drivertrace, frames, network, pulse, stats


class StatsTest(unittest.TestCase):
    def test_percentile(self):
        self.assertEqual(stats.percentile([1, 2, 3, 4, 5], 50), 3)
        self.assertAlmostEqual(stats.percentile([0, 10], 25), 2.5)
        with self.assertRaises(ValueError):
            stats.percentile([], 50)

    def test_comparison_is_honest(self):
        clear = stats.compare([100, 101, 99], [80, 81, 79], lower_is_better=True)
        self.assertEqual((clear["verdict"], clear["percent"]), ("better", -20.0))
        self.assertEqual(stats.compare([100, 101, 99], [80, 81, 79], lower_is_better=False)["verdict"], "worse")
        self.assertEqual(stats.compare([100, 140, 60], [95, 130, 70], lower_is_better=True)["verdict"], "same")
        self.assertEqual(stats.compare([100], [50], lower_is_better=True)["verdict"], "too-few")
        self.assertEqual(stats.compare([5, 5, 5], [5, 5, 5], lower_is_better=True)["verdict"], "same")


class PulseTest(unittest.TestCase):
    def test_finds_jumps_of_the_clock(self):
        moments = iter([0, 1_000, 2_000, 152_000, 153_000, 2_000_000, 3_000_000_000])
        gaps, length = pulse.watch(1, clock=lambda: next(moments))
        self.assertEqual(gaps[0], (2_000, 150_000))
        self.assertEqual(length, 3_000_000_000)

    def test_summary(self):
        result = pulse.summary([(0, 30_000), (60_000_000, 600_000)], 1_000_000_000)
        self.assertEqual((result["longest_us"], result["lost_percent"]), (600.0, 0.063))
        self.assertEqual(result["curve"][:2], [30.0, 600.0])
        self.assertEqual({row["us"]: row["per_minute"] for row in result["levels"]}[500], 60.0)
        self.assertEqual(pulse.summary([], 1_000_000_000)["longest_us"], 0.0)

    def test_core_load(self):
        self.assertEqual(pulse.load_between([(0, 0, 0)], [(1000, 50, 10)]), [{"dpc": 5.0, "interrupt": 1.0}])
        self.assertEqual(pulse.busiest([{"dpc": 1, "interrupt": 0}, {"dpc": 2, "interrupt": 0}]), 1)
        self.assertTrue(pulse.core_times())


class NetworkTest(unittest.TestCase):
    def test_numbers(self):
        result = network.describe([10.0, 12.0, None, 11.0])
        self.assertEqual((result["median_ms"], result["loss_percent"], result["jitter_ms"]), (11.0, 25.0, 1.5))
        self.assertIsNone(network.describe([None])["median_ms"])

    def test_own_address_answers(self):
        self.assertIsNotNone(network.series("127.0.0.1", 2, lambda: False)["median_ms"])

    def test_host_names(self):
        for bad in ("", "a b", "http://x", "x/y", "user@x"):
            with self.assertRaises(ValueError):
                network.resolve(bad)
        self.assertEqual(network.resolve("127.0.0.1"), "127.0.0.1")

    def test_targets(self):
        with mock.patch.object(network, "series", return_value={"median_ms": 1}):
            rows = network.run("192.168.1.1", lambda *_: None, lambda: False, 1, "localhost")["targets"]
            self.assertEqual([row["kind"] for row in rows], ["router", "internet", "internet", "own"])
            self.assertEqual(len(network.run(None, lambda *_: None, lambda: False, 1)["targets"]), 2)

    def test_extra_delay_under_load(self):
        self.assertEqual(network._extra({"median_ms": 10}, {"median_ms": 60}), 50)
        self.assertIsNone(network._extra({"median_ms": None}, {"median_ms": 60}))


class TraceTest(unittest.TestCase):
    def test_time_per_driver(self):
        images = [(1000, 500, "\\SystemRoot\\System32\\drivers\\net.sys"), (5000, 100, "gpu.sys")]
        calls = [
            (1200, 0, 100, False),
            (1300, 1000, 3000, True),
            (5050, 4000, 4010, False),
            (9999, 5000, 1_000_000, False),
        ]
        result = drivertrace.evaluate(images, calls, 1_000_000)
        rows = {row["file"]: row for row in result["drivers"]}
        self.assertEqual((rows["net.sys"]["dpcs"], rows["net.sys"]["interrupts"]), (1, 1))
        self.assertEqual((rows["net.sys"]["longest_us"], rows["net.sys"]["over_100us"]), (2000.0, 1))
        self.assertIn("?", rows)

    def test_paths(self):
        self.assertTrue(
            drivertrace.driver_file("\\SystemRoot\\System32\\ntoskrnl.exe")
            .lower()
            .endswith("windows\\system32\\ntoskrnl.exe")
        )
        self.assertIn("\\drivers\\x.sys", drivertrace.driver_file("x.sys"))
        facts = drivertrace.file_texts(
            drivertrace.driver_file("\\SystemRoot\\System32\\ntoskrnl.exe"), drivertrace.ABOUT
        )
        self.assertIn("Microsoft", facts["maker"])
        self.assertEqual(drivertrace.file_texts("C:\\missing.sys", drivertrace.ABOUT), {})


class FramesTest(Folder):
    HEAD = "Application,SwapChainAddress,PresentMode,MsBetweenPresents,MsGPUBusy,MsClickToPhotonLatency\n"

    def csv(self, times, extra=""):
        rows = "".join(f"game.exe,0x1,Hardware: Independent Flip,{time},5.0,NA\n" for time in times)
        return "\ufeff" + self.HEAD + rows + extra

    def test_rates_and_hitches(self):
        result = frames.parse(self.csv([10.0] * 198 + [40.0, 40.0], "dwm.exe,0x2,Composed: Flip,16,1,NA\n"))
        self.assertEqual((result["program"], result["frames"], result["hitches"]), ("game.exe", 200, 2))
        self.assertEqual((result["average_fps"], result["low_fps"]), (97.1, 25.0))
        self.assertEqual((result["gpu_busy_ms"], result["click_ms"]), (5.0, None))
        self.assertEqual(result["mode"], "Hardware: Independent Flip")

    def test_other_formats(self):
        old = "//comment\nApplication,FrameTime\n" + "g.exe,8.0\n" * 150
        self.assertEqual(frames.parse(old)["average_fps"], 125.0)
        for text, reason in (
            ("a,b\n1,2\n", "format-unknown"),
            (self.HEAD, "no-frames"),
            (self.csv([10.0] * 5), "too-few-frames"),
        ):
            with self.subTest(reason=reason), self.assertRaisesRegex(frames.FrameError, reason):
                frames.parse(text)

    def test_tool_is_checked(self):
        self.assertFalse(frames.ready(self.data))
        frames.tool(self.data).parent.mkdir()
        frames.tool(self.data).write_bytes(b"fake")
        self.assertFalse(frames.ready(self.data))
        with self.assertRaisesRegex(frames.FrameError, "checksum-wrong"):
            frames.record(self.data, "game.exe", 10)
        with self.assertRaisesRegex(frames.FrameError, "process-name"):
            frames.record(self.data, "..\\x.exe & calc", 10)

    def test_download_refuses_a_wrong_file(self):
        with (
            mock.patch.object(frames.urllib.request, "urlopen") as opened,
            self.assertRaisesRegex(frames.FrameError, "checksum-wrong"),
        ):
            opened.return_value.__enter__.return_value.read.return_value = b"something else"
            frames.download(self.data)
        self.assertFalse(frames.tool(self.data).exists())


class DriverTest(unittest.TestCase):
    LIST = (
        b"<LookupValueSearch><LookupValues>"
        b"<LookupValue ParentID='120'><Name>GeForce RTX 3070 Ti</Name><Value>933</Value></LookupValue>"
        b"<LookupValue ParentID='123'><Name>GeForce RTX 3070 Ti Laptop GPU</Name><Value>980</Value></LookupValue>"
        b"</LookupValues></LookupValueSearch>"
    )

    def answer(self, version):
        info = {
            "Version": version,
            "ReleaseDateTime": "Tue Dec 01, 2026",
            "DownloadURL": "https://us.download.nvidia.com/x.exe",
            "DetailsURL": "https://www.nvidia.com/en-us/drivers/details/1/",
        }
        return json.dumps({"IDS": [{"downloadInfo": info}]}).encode()

    def check(self, version, name="NVIDIA GeForce RTX 3070 Ti"):
        gpu = {"vendor": "nvidia", "name": name, "driver_shown": "617.14"}
        with mock.patch.object(drivers, "_get", side_effect=[self.LIST, self.answer(version), self.answer(version)]):
            return drivers.check(gpu, win11=True, laptop=False)

    def test_newer_and_current(self):
        newer = self.check("621.47")
        self.assertEqual((newer["state"], newer["game"]["date"]), ("newer", "2026-12-01"))
        self.assertEqual(self.check("617.14")["state"], "current")

    def test_unknown_cards_and_other_makers(self):
        self.assertEqual(self.check("1.0", name="Mystery Card")["state"], "unknown")
        manual = drivers.check({"vendor": "amd", "name": "x", "driver_shown": "1"}, True, False)
        self.assertEqual((manual["state"], manual["page"][:20]), ("manual", "https://www.amd.com/"))
        with mock.patch.object(drivers, "_get", side_effect=OSError):
            offline = drivers.check({"vendor": "nvidia", "name": "x", "driver_shown": "1"}, True, False)
        self.assertEqual(offline["state"], "unknown")

    def test_laptop_cards_are_different(self):
        self.assertEqual(drivers.product("NVIDIA GeForce RTX 3070 Ti", True, self.LIST), ("123", "980"))
        self.assertEqual(drivers.product("NVIDIA GeForce RTX 3070 Ti", False, self.LIST), ("120", "933"))

    def test_only_official_files(self):
        info = {
            "IDS": [{"downloadInfo": {"Version": "1", "DownloadURL": "https://evil.example/x.exe", "DetailsURL": "x"}}]
        }
        with mock.patch.object(drivers, "_get", return_value=json.dumps(info).encode()):
            found = drivers._latest("1", "2", True, False)
        self.assertEqual((found["file"], found["page"]), (None, drivers.PAGES["nvidia"]))

    def test_frame_cap(self):
        self.assertEqual([drivers.frame_cap(hz) for hz in (60, 144, 165, 240, 360)], [59, 138, 157, 224, 324])


if __name__ == "__main__":
    unittest.main()
