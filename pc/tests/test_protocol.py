#!/usr/bin/env python3
"""Unit tests. Run from the pc/ directory:  python -m unittest discover tests -v"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import xpad_daemon  # noqa: E402
from xpad_protocol import (  # noqa: E402
    BTN_A,
    BTN_DPAD_LEFT,
    BTN_Y,
    FRAME_SIZE,
    FT_HELLO,
    FT_INPUT,
    MAGIC,
    PRESET_PLAYSTATION,
    Frame,
    ProtocolError,
    hello_frame,
    to_float,
    trigger_to_float,
)


class TestFrameCodec(unittest.TestCase):
    def test_frame_is_sixteen_bytes(self):
        self.assertEqual(FRAME_SIZE, 16)
        self.assertEqual(len(Frame().pack()), 16)

    def test_roundtrip(self):
        original = Frame(
            ftype=FT_INPUT,
            buttons=BTN_A | BTN_Y | BTN_DPAD_LEFT,
            lx=-32768, ly=32767, rx=123, ry=-456, lt=0, rt=255,
        )
        decoded = Frame.unpack(original.pack())
        self.assertEqual(decoded, original)

    def test_magic_prefix(self):
        self.assertTrue(Frame().pack().startswith(MAGIC))

    def test_bad_magic_rejected(self):
        corrupt = b"ZZ" + Frame().pack()[2:]
        with self.assertRaises(ProtocolError):
            Frame.unpack(corrupt)

    def test_short_frame_rejected(self):
        with self.assertRaises(ProtocolError):
            Frame.unpack(Frame().pack()[:-1])

    def test_axis_range_enforced(self):
        with self.assertRaises(ProtocolError):
            Frame(lx=40000).pack()
        with self.assertRaises(ProtocolError):
            Frame(lt=300).pack()

    def test_button_list(self):
        f = Frame(buttons=BTN_A | BTN_Y)
        self.assertEqual(sorted(f.button_list()), ["A", "Y"])

    def test_hello_frame(self):
        decoded = Frame.unpack(hello_frame(PRESET_PLAYSTATION, device_model=3))
        self.assertEqual(decoded.ftype, FT_HELLO)
        self.assertEqual(decoded.preset, PRESET_PLAYSTATION)
        self.assertEqual(decoded.device_model, 3)

    def test_hello_rejects_unknown_preset(self):
        with self.assertRaises(ProtocolError):
            hello_frame(99)

    def test_scalers(self):
        self.assertAlmostEqual(to_float(32767), 1.0)
        self.assertAlmostEqual(to_float(0), 0.0)
        self.assertAlmostEqual(to_float(-32768), -1.0)
        self.assertAlmostEqual(trigger_to_float(255), 1.0)
        self.assertAlmostEqual(trigger_to_float(0), 0.0)


class TestAxisConditioning(unittest.TestCase):
    def cond(self, **kw):
        frame = Frame(**kw)
        return xpad_daemon.PadBackend._axes(frame, 0.10, False, False)

    def test_inside_deadzone_is_zero(self):
        lx, ly, _, _ = self.cond(lx=1000, ly=1000)
        self.assertEqual((lx, ly), (0.0, 0.0))

    def test_full_deflection_reaches_one(self):
        lx, _, _, _ = self.cond(lx=32767)
        self.assertAlmostEqual(lx, 1.0, places=3)

    def test_deadzone_rescale_is_continuous(self):
        # just outside the deadzone should be near zero, not a jump to 0.1
        lx, _, _, _ = self.cond(lx=int(0.105 * 32767))
        self.assertLess(abs(lx), 0.02)

    def test_invert_y(self):
        frame = Frame(ly=20000)
        _, normal, _, _ = xpad_daemon.PadBackend._axes(frame, 0.0, False, False)
        _, flipped, _, _ = xpad_daemon.PadBackend._axes(frame, 0.0, True, False)
        self.assertAlmostEqual(normal, -flipped)

    def test_swap_sticks(self):
        frame = Frame(lx=30000, rx=-30000)
        lx, _, rx, _ = xpad_daemon.PadBackend._axes(frame, 0.0, False, True)
        self.assertLess(lx, 0)
        self.assertGreater(rx, 0)


class TestConfig(unittest.TestCase):
    def test_defaults(self):
        cfg = xpad_daemon.build_config(xpad_daemon.parse_args([]))
        self.assertEqual(cfg["port"], 7777)
        self.assertFalse(cfg["dry_run"])

    def test_cli_override(self):
        cfg = xpad_daemon.build_config(
            xpad_daemon.parse_args(["--port", "9000", "--dry-run"])
        )
        self.assertEqual(cfg["port"], 9000)
        self.assertTrue(cfg["dry_run"])

    def test_force_preset_resolves_to_id(self):
        cfg = xpad_daemon.build_config(
            xpad_daemon.parse_args(["--force-preset", "playstation"])
        )
        self.assertEqual(cfg["force_preset"], PRESET_PLAYSTATION)

    def test_bad_deadzone_rejected(self):
        with self.assertRaises(ValueError):
            xpad_daemon.build_config(xpad_daemon.parse_args(["--deadzone", "1.5"]))


class TestDryRunBackend(unittest.TestCase):
    def test_apply_and_neutral_do_not_raise(self):
        backend = xpad_daemon.DryRunBackend()
        backend.apply(Frame(buttons=BTN_A, lx=20000), 0.05, False, False)
        backend.neutral()
        backend.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
