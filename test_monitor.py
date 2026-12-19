import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, patch

import monitor


class DetectionTests(unittest.TestCase):
    def test_prefers_aux_and_rejects_ambiguous_displays(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            port = root / "card1-DP-2"
            (port / "i2c-17").mkdir(parents=True)
            (root / "i2c-9").mkdir()
            (port / "ddc").symlink_to(root / "i2c-9")
            edid = bytearray(128)
            edid[8:10] = b"\x09\xd1"
            edid[54:72] = b"\0\0\0\xfc\0BenQ EW2790U\n"
            edid[-1] = -sum(edid) % 256
            (port / "edid").write_bytes(edid)
            self.assertEqual(monitor.find_monitor(root), ("DP-2", Path("/dev/i2c-17")))
            second = root / "card1-DP-3"
            (second / "i2c-18").mkdir(parents=True)
            (second / "edid").write_bytes(edid)
            with self.assertRaisesRegex(OSError, "found 2"):
                monitor.find_monitor(root)
            edid[60] ^= 1
            (second / "edid").write_bytes(edid)
            self.assertEqual(monitor.find_monitor(root)[0], "DP-2")


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.bus = Mock()
        self.bus.write.side_effect = len
        self.enterContext(patch("monitor.connect", return_value=nullcontext(self.bus)))
        self.enterContext(patch("monitor.time.sleep"))

    def test_relative_brightness_retries_bad_checksum_and_verifies(self):
        self.bus.read.side_effect = [
            bytes.fromhex("6e 88 02 00 10 00 00 64 00 0e 00"),
            bytes.fromhex("6e 88 02 00 10 00 00 64 00 0e ce"),
            bytes.fromhex("6e 88 02 00 10 00 00 64 00 13 d3"),
        ]
        self.assertEqual(monitor.change(None, "brightness", "+5"), "19")
        self.bus.write.assert_any_call(bytes.fromhex("51 84 03 10 00 13 bb"))

    def test_rejects_volume_outside_hardware_range_before_writing(self):
        self.bus.read.return_value = bytes.fromhex("6e 88 02 00 62 00 00 32 00 22 c6")
        with self.assertRaises(ValueError):
            monitor.change(None, "volume", "51")
        self.assertEqual(self.bus.write.call_count, 1)

    def test_picture_preset_ignored_by_monitor_is_not_reported_as_success(self):
        self.bus.read.return_value = bytes.fromhex("6e 88 02 00 dc 00 04 28 00 00 44")
        with self.assertRaisesRegex(OSError, "reads Standard"):
            monitor.change(None, "mode", "srgb")
        self.bus.write.assert_any_call(bytes.fromhex("51 84 03 dc 00 0a 6e"))

    def test_input_switch_does_not_require_readback_after_disconnect(self):
        self.bus.read.side_effect = [bytes.fromhex("6e 88 02 00 60 00 00 03 00 13 c4")]
        monitor.change(None, "input", "HDMI3")
        self.bus.write.assert_called_with(bytes.fromhex("51 84 03 60 00 16 ce"))
