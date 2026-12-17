#!/usr/bin/env python3
"""
xpad_daemon.py — wired iPhone -> virtual game controller bridge.

Reads 16-byte input frames from the Xpad iOS app over a usbmux TCP-over-USB
tunnel and injects them into a ViGEmBus virtual controller (Xbox 360 or
DualShock 4, selected by the preset the phone announces).

Typical use:

    python xpad_daemon.py --spawn-iproxy --verbose
    python xpad_daemon.py --dry-run --verbose          # no driver needed
    python xpad_daemon.py --config config.json

Exit codes:
    0 clean shutdown
    2 bad arguments / bad config
    3 virtual pad could not be created (driver missing)
    4 usbmux tunnel could not be started
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import shutil
import signal
import socket
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from xpad_protocol import (  # noqa: E402
    BTN_A,
    BTN_B,
    BTN_BACK,
    BTN_DPAD_DOWN,
    BTN_DPAD_LEFT,
    BTN_DPAD_RIGHT,
    BTN_DPAD_UP,
    BTN_GUIDE,
    BTN_LEFT_SHOULDER,
    BTN_LEFT_THUMB,
    BTN_RIGHT_SHOULDER,
    BTN_RIGHT_THUMB,
    BTN_START,
    BTN_X,
    BTN_Y,
    DEVICE_NAMES,
    FRAME_SIZE,
    FT_HELLO,
    FT_INPUT,
    FT_PING,
    MAGIC,
    PRESET_IDS,
    PRESET_NAMES,
    PRESET_PLAYSTATION,
    PRESET_SWITCH,
    PRESET_XBOX,
    Frame,
    ProtocolError,
    to_float,
    trigger_to_float,
)

LOG = logging.getLogger("xpad")
_running = True

DEFAULTS = {
    "host": "127.0.0.1",
    "port": 7777,
    "device_port": 7777,
    "spawn_iproxy": False,
    "iproxy_path": None,
    "deadzone": 0.06,
    "trigger_threshold": 0.02,
    "invert_y": False,
    "swap_sticks": False,
    "force_preset": None,
    "timeout_ms": 750,
    "retry_sec": 1.5,
    "dry_run": False,
    "log_file": None,
    "verbose": False,
}


# --------------------------------------------------------------------------
# Virtual pad backends
# --------------------------------------------------------------------------
class PadBackend:
    """Common interface for every emulated controller."""

    name = "abstract"

    def apply(self, frame: Frame, deadzone: float, invert_y: bool, swap: bool):
        raise NotImplementedError

    def neutral(self):
        raise NotImplementedError

    def close(self):
        pass

    # shared axis conditioning
    @staticmethod
    def _axes(frame: Frame, deadzone: float, invert_y: bool, swap: bool):
        lx, ly = to_float(frame.lx), to_float(frame.ly)
        rx, ry = to_float(frame.rx), to_float(frame.ry)
        if swap:
            lx, ly, rx, ry = rx, ry, lx, ly
        if invert_y:
            ly, ry = -ly, -ry

        def dz(x, y):
            mag = (x * x + y * y) ** 0.5
            if mag <= deadzone or mag == 0.0:
                return 0.0, 0.0
            # rescale so travel starts at the deadzone edge, not at zero
            scale = (mag - deadzone) / (1.0 - deadzone) / mag
            return max(-1.0, min(1.0, x * scale)), max(-1.0, min(1.0, y * scale))

        lx, ly = dz(lx, ly)
        rx, ry = dz(rx, ry)
        return lx, ly, rx, ry


class DryRunBackend(PadBackend):
    """Prints state instead of touching a driver. Used by --dry-run."""

    name = "dry-run"

    def __init__(self):
        self._last = None
        LOG.info("backend: dry-run (no virtual device will be created)")

    def apply(self, frame, deadzone, invert_y, swap):
        lx, ly, rx, ry = self._axes(frame, deadzone, invert_y, swap)
        snapshot = (
            frame.buttons,
            round(lx, 2),
            round(ly, 2),
            round(rx, 2),
            round(ry, 2),
            frame.lt,
            frame.rt,
        )
        if snapshot != self._last:
            self._last = snapshot
            LOG.info(
                "BTN=%-28s L=(%+.2f,%+.2f) R=(%+.2f,%+.2f) LT=%3d RT=%3d",
                ",".join(frame.button_list()) or "-",
                lx, ly, rx, ry, frame.lt, frame.rt,
            )

    def neutral(self):
        self._last = None
        LOG.debug("dry-run: neutral")


class X360Backend(PadBackend):
    """Xbox 360 pad via ViGEmBus. Used for the Xbox and Switch presets."""

    name = "xbox360"

    def __init__(self, vg):
        self.vg = vg
        self.pad = vg.VX360Gamepad()
        self.map = {
            BTN_DPAD_UP: vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_UP,
            BTN_DPAD_DOWN: vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_DOWN,
            BTN_DPAD_LEFT: vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_LEFT,
            BTN_DPAD_RIGHT: vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_RIGHT,
            BTN_START: vg.XUSB_BUTTON.XUSB_GAMEPAD_START,
            BTN_BACK: vg.XUSB_BUTTON.XUSB_GAMEPAD_BACK,
            BTN_LEFT_THUMB: vg.XUSB_BUTTON.XUSB_GAMEPAD_LEFT_THUMB,
            BTN_RIGHT_THUMB: vg.XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_THUMB,
            BTN_LEFT_SHOULDER: vg.XUSB_BUTTON.XUSB_GAMEPAD_LEFT_SHOULDER,
            BTN_RIGHT_SHOULDER: vg.XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_SHOULDER,
            BTN_GUIDE: vg.XUSB_BUTTON.XUSB_GAMEPAD_GUIDE,
            BTN_A: vg.XUSB_BUTTON.XUSB_GAMEPAD_A,
            BTN_B: vg.XUSB_BUTTON.XUSB_GAMEPAD_B,
            BTN_X: vg.XUSB_BUTTON.XUSB_GAMEPAD_X,
            BTN_Y: vg.XUSB_BUTTON.XUSB_GAMEPAD_Y,
        }
        self.prev = 0
        LOG.info("backend: virtual Xbox 360 controller ready")

    def apply(self, frame, deadzone, invert_y, swap):
        changed = frame.buttons ^ self.prev
        if changed:
            for mask, btn in self.map.items():
                if changed & mask:
                    if frame.buttons & mask:
                        self.pad.press_button(button=btn)
                    else:
                        self.pad.release_button(button=btn)
            self.prev = frame.buttons

        lx, ly, rx, ry = self._axes(frame, deadzone, invert_y, swap)
        self.pad.left_joystick_float(x_value_float=lx, y_value_float=ly)
        self.pad.right_joystick_float(x_value_float=rx, y_value_float=ry)
        self.pad.left_trigger_float(value_float=trigger_to_float(frame.lt))
        self.pad.right_trigger_float(value_float=trigger_to_float(frame.rt))
        self.pad.update()

    def neutral(self):
        self.pad.reset()
        self.pad.update()
        self.prev = 0


class DS4Backend(PadBackend):
    """DualShock 4 pad via ViGEmBus. Used for the PlayStation preset."""

    name = "ds4"

    def __init__(self, vg):
        self.vg = vg
        self.pad = vg.VDS4Gamepad()
        self.map = {
            BTN_START: vg.DS4_BUTTONS.DS4_BUTTON_OPTIONS,
            BTN_BACK: vg.DS4_BUTTONS.DS4_BUTTON_SHARE,
            BTN_LEFT_THUMB: vg.DS4_BUTTONS.DS4_BUTTON_THUMB_LEFT,
            BTN_RIGHT_THUMB: vg.DS4_BUTTONS.DS4_BUTTON_THUMB_RIGHT,
            BTN_LEFT_SHOULDER: vg.DS4_BUTTONS.DS4_BUTTON_SHOULDER_LEFT,
            BTN_RIGHT_SHOULDER: vg.DS4_BUTTONS.DS4_BUTTON_SHOULDER_RIGHT,
            BTN_A: vg.DS4_BUTTONS.DS4_BUTTON_CROSS,
            BTN_B: vg.DS4_BUTTONS.DS4_BUTTON_CIRCLE,
            BTN_X: vg.DS4_BUTTONS.DS4_BUTTON_SQUARE,
            BTN_Y: vg.DS4_BUTTONS.DS4_BUTTON_TRIANGLE,
        }
        self.dpad = vg.DS4_DPAD_DIRECTIONS
        self.prev = 0
        self.prev_dpad = None
        LOG.info("backend: virtual DualShock 4 controller ready")

    def _dpad_for(self, buttons):
        up = bool(buttons & BTN_DPAD_UP)
        down = bool(buttons & BTN_DPAD_DOWN)
        left = bool(buttons & BTN_DPAD_LEFT)
        right = bool(buttons & BTN_DPAD_RIGHT)
        d = self.dpad
        if up and right:
            return d.DS4_BUTTON_DPAD_NORTHEAST
        if up and left:
            return d.DS4_BUTTON_DPAD_NORTHWEST
        if down and right:
            return d.DS4_BUTTON_DPAD_SOUTHEAST
        if down and left:
            return d.DS4_BUTTON_DPAD_SOUTHWEST
        if up:
            return d.DS4_BUTTON_DPAD_NORTH
        if down:
            return d.DS4_BUTTON_DPAD_SOUTH
        if left:
            return d.DS4_BUTTON_DPAD_WEST
        if right:
            return d.DS4_BUTTON_DPAD_EAST
        return d.DS4_BUTTON_DPAD_NONE

    def apply(self, frame, deadzone, invert_y, swap):
        changed = frame.buttons ^ self.prev
        if changed:
            for mask, btn in self.map.items():
                if changed & mask:
                    if frame.buttons & mask:
                        self.pad.press_button(button=btn)
                    else:
                        self.pad.release_button(button=btn)
            self.prev = frame.buttons

        direction = self._dpad_for(frame.buttons)
        if direction != self.prev_dpad:
            self.pad.directional_pad(direction=direction)
            self.prev_dpad = direction

        lx, ly, rx, ry = self._axes(frame, deadzone, invert_y, swap)
        self.pad.left_joystick_float(x_value_float=lx, y_value_float=ly)
        self.pad.right_joystick_float(x_value_float=rx, y_value_float=ry)
        self.pad.left_trigger_float(value_float=trigger_to_float(frame.lt))
        self.pad.right_trigger_float(value_float=trigger_to_float(frame.rt))
        self.pad.update()

    def neutral(self):
        self.pad.reset()
        self.pad.directional_pad(direction=self.dpad.DS4_BUTTON_DPAD_NONE)
        self.pad.update()
        self.prev = 0
        self.prev_dpad = self.dpad.DS4_BUTTON_DPAD_NONE


def make_backend(preset: int, dry_run: bool) -> PadBackend:
    """Create the virtual device matching the announced preset."""
    if dry_run:
        return DryRunBackend()
    try:
        import vgamepad as vg
    except ImportError as exc:
        raise RuntimeError(
            "vgamepad is not installed. Run: pip install -r requirements.txt"
        ) from exc

    if preset == PRESET_PLAYSTATION:
        return DS4Backend(vg)
    # Xbox and Switch presets both emulate XInput; the Switch preset only
    # changes the glyphs drawn on the phone, never the semantics of a press.
    return X360Backend(vg)


# --------------------------------------------------------------------------
# usbmux tunnel
# --------------------------------------------------------------------------
class IproxyTunnel:
    """Managed iproxy child process (TCP over the USB cable)."""

    SEARCH_PATHS = [
        r"C:\Program Files\Common Files\Apple\Mobile Device Support\iproxy.exe",
        r"C:\Program Files (x86)\Common Files\Apple\Mobile Device Support\iproxy.exe",
        "/usr/local/bin/iproxy",
        "/opt/homebrew/bin/iproxy",
        "/usr/bin/iproxy",
    ]

    def __init__(self, local_port, device_port, binary=None):
        self.local_port = local_port
        self.device_port = device_port
        self.binary = binary or self.locate()
        self.proc = None

    @classmethod
    def locate(cls):
        for name in ("iproxy", "iproxy.exe"):
            found = shutil.which(name)
            if found:
                return found
        for path in cls.SEARCH_PATHS:
            if os.path.isfile(path):
                return path
        return None

    def start(self):
        if not self.binary:
            raise FileNotFoundError(
                "iproxy not found. Install libimobiledevice (Windows: install "
                "iTunes/Apple Devices, then get iproxy.exe from the "
                "libimobiledevice-win32 release), or start iproxy yourself and "
                "drop --spawn-iproxy."
            )
        cmd = [self.binary, str(self.local_port), str(self.device_port)]
        LOG.info("tunnel: %s", " ".join(cmd))
        self.proc = subprocess.Popen(
            cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        time.sleep(0.7)
        if self.proc.poll() is not None:
            raise RuntimeError(
                "iproxy exited immediately — is the phone plugged in and trusted?"
            )

    def stop(self):
        if self.proc and self.proc.poll() is None:
            LOG.info("tunnel: stopping")
            self.proc.terminate()
            try:
                self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.proc.kill()


# --------------------------------------------------------------------------
# Session handling
# --------------------------------------------------------------------------
def read_exact(sock, count):
    buf = bytearray()
    while len(buf) < count:
        chunk = sock.recv(count - len(buf))
        if not chunk:
            return None
        buf.extend(chunk)
    return bytes(buf)


def resync(sock):
    """Byte-scan until MAGIC lands on a boundary, then read the rest."""
    window = bytearray()
    while _running:
        byte = sock.recv(1)
        if not byte:
            return None
        window.extend(byte)
        if len(window) > len(MAGIC):
            del window[0]
        if bytes(window) == MAGIC:
            rest = read_exact(sock, FRAME_SIZE - len(MAGIC))
            return None if rest is None else MAGIC + rest
    return None


class Session:
    def __init__(self, sock, cfg):
        self.sock = sock
        self.cfg = cfg
        self.backend = None
        self.preset = None
        self.frames = 0
        self.dropped = 0

    def _ensure_backend(self, preset):
        forced = self.cfg["force_preset"]
        if forced is not None:
            preset = forced
        if self.backend is not None and preset == self.preset:
            return
        if self.backend is not None:
            self.backend.neutral()
            self.backend.close()
        self.backend = make_backend(preset, self.cfg["dry_run"])
        self.preset = preset
        LOG.info("preset active: %s -> %s",
                 PRESET_NAMES.get(preset, preset), self.backend.name)

    def run(self):
        self.sock.settimeout(self.cfg["timeout_ms"] / 1000.0)
        synced = True
        last_stats = time.monotonic()

        # Some phones may start streaming INPUT before HELLO lands; make sure a
        # backend always exists so we never drop the first frames.
        self._ensure_backend(self.cfg["force_preset"] or PRESET_XBOX)

        while _running:
            try:
                raw = read_exact(self.sock, FRAME_SIZE) if synced else resync(self.sock)
            except socket.timeout:
                LOG.warning("no input for %d ms — neutralizing", self.cfg["timeout_ms"])
                self.backend.neutral()
                synced = False
                continue

            if raw is None:
                LOG.info("peer closed the connection")
                return

            try:
                frame = Frame.unpack(raw)
            except ProtocolError as exc:
                self.dropped += 1
                LOG.debug("bad frame (%s) — resyncing", exc)
                synced = False
                continue

            synced = True

            if frame.ftype == FT_HELLO:
                LOG.info(
                    "handshake: proto v%d, preset=%s, device=%s",
                    frame.version,
                    PRESET_NAMES.get(frame.preset, "?"),
                    DEVICE_NAMES.get(frame.device_model, "?"),
                )
                self._ensure_backend(frame.preset)
                continue

            if frame.ftype == FT_PING:
                continue

            if frame.ftype != FT_INPUT:
                LOG.debug("ignoring unknown frame type %d", frame.ftype)
                continue

            self.backend.apply(
                frame,
                self.cfg["deadzone"],
                self.cfg["invert_y"],
                self.cfg["swap_sticks"],
            )
            self.frames += 1

            now = time.monotonic()
            if now - last_stats >= 2.0:
                LOG.debug(
                    "%.0f Hz | dropped=%d | buttons=0x%04X",
                    self.frames / (now - last_stats), self.dropped, frame.buttons,
                )
                self.frames = 0
                last_stats = now

    def close(self):
        if self.backend:
            self.backend.neutral()
            self.backend.close()


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------
def _stop(signum, _frame):
    global _running
    _running = False
    LOG.info("signal %s — shutting down", signum)


def load_config(path):
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    unknown = set(data) - set(DEFAULTS)
    if unknown:
        raise ValueError(f"unknown config keys: {sorted(unknown)}")
    return data


def build_config(args):
    cfg = dict(DEFAULTS)
    if args.config:
        cfg.update(load_config(args.config))
    for key in DEFAULTS:
        value = getattr(args, key, None)
        if value is not None and value is not False:
            cfg[key] = value
        elif value is True:
            cfg[key] = True
    if isinstance(cfg["force_preset"], str):
        if cfg["force_preset"] not in PRESET_IDS:
            raise ValueError(
                f"force_preset must be one of {sorted(PRESET_IDS)}"
            )
        cfg["force_preset"] = PRESET_IDS[cfg["force_preset"]]
    if not 0.0 <= cfg["deadzone"] < 0.9:
        raise ValueError("deadzone must be in [0.0, 0.9)")
    if cfg["timeout_ms"] < 50:
        raise ValueError("timeout_ms must be >= 50")
    return cfg


def parse_args(argv=None):
    ap = argparse.ArgumentParser(
        description="Wired iPhone -> virtual game controller bridge."
    )
    ap.add_argument("--config", help="JSON config file; CLI flags win over it")
    ap.add_argument("--host", help="local endpoint exposed by iproxy")
    ap.add_argument("--port", type=int, help="local TCP port (default 7777)")
    ap.add_argument("--device-port", type=int, dest="device_port",
                    help="port the iOS app listens on (default 7777)")
    ap.add_argument("--spawn-iproxy", action="store_true", dest="spawn_iproxy",
                    help="start and manage iproxy automatically")
    ap.add_argument("--iproxy-path", dest="iproxy_path", help="explicit iproxy binary")
    ap.add_argument("--deadzone", type=float, help="radial stick deadzone, 0..0.9")
    ap.add_argument("--invert-y", action="store_true", dest="invert_y")
    ap.add_argument("--swap-sticks", action="store_true", dest="swap_sticks")
    ap.add_argument("--force-preset", dest="force_preset",
                    choices=sorted(PRESET_IDS),
                    help="override whatever preset the phone announces")
    ap.add_argument("--timeout-ms", type=int, dest="timeout_ms",
                    help="watchdog window before the pad is neutralized")
    ap.add_argument("--retry-sec", type=float, dest="retry_sec")
    ap.add_argument("--dry-run", action="store_true", dest="dry_run",
                    help="log input instead of creating a virtual device")
    ap.add_argument("--log-file", dest="log_file")
    ap.add_argument("--verbose", "-v", action="store_true")
    ap.add_argument("--list-presets", action="store_true",
                    help="print supported presets and exit")
    return ap.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)

    if args.list_presets:
        for pid, name in sorted(PRESET_NAMES.items()):
            emulated = "DualShock 4" if pid == PRESET_PLAYSTATION else "Xbox 360"
            note = " (glyphs only; emulates XInput)" if pid == PRESET_SWITCH else ""
            print(f"{pid}  {name:<12} -> {emulated}{note}")
        return 0

    try:
        cfg = build_config(args)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        sys.stderr.write(f"config error: {exc}\n")
        return 2

    handlers = [logging.StreamHandler(sys.stdout)]
    if cfg["log_file"]:
        handlers.append(logging.FileHandler(cfg["log_file"], encoding="utf-8"))
    logging.basicConfig(
        level=logging.DEBUG if cfg["verbose"] else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(message)s",
        datefmt="%H:%M:%S",
        handlers=handlers,
    )

    signal.signal(signal.SIGINT, _stop)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _stop)

    # Fail fast if the driver is missing, before we open any sockets.
    try:
        probe = make_backend(cfg["force_preset"] or PRESET_XBOX, cfg["dry_run"])
        probe.neutral()
        probe.close()
    except Exception as exc:  # noqa: BLE001 - surface any driver failure clearly
        LOG.error("virtual pad unavailable: %s", exc)
        LOG.error("install ViGEmBus: https://github.com/nefarius/ViGEmBus/releases")
        LOG.error("or re-run with --dry-run to test the pipeline without it")
        return 3

    tunnel = None
    if cfg["spawn_iproxy"]:
        try:
            tunnel = IproxyTunnel(cfg["port"], cfg["device_port"], cfg["iproxy_path"])
            tunnel.start()
        except Exception as exc:  # noqa: BLE001
            LOG.error("tunnel failed: %s", exc)
            return 4

    LOG.info("waiting for the phone on %s:%d", cfg["host"], cfg["port"])
    try:
        while _running:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            sock.settimeout(3.0)
            try:
                sock.connect((cfg["host"], cfg["port"]))
            except (socket.timeout, ConnectionRefusedError, OSError) as exc:
                LOG.debug("connect failed (%s) — retrying", exc)
                sock.close()
                time.sleep(cfg["retry_sec"])
                continue

            LOG.info("connected — controller live")
            session = Session(sock, cfg)
            try:
                session.run()
            except Exception as exc:  # noqa: BLE001
                LOG.exception("session error: %s", exc)
            finally:
                session.close()
                sock.close()
                LOG.info("disconnected")
                if _running:
                    time.sleep(cfg["retry_sec"])
    finally:
        if tunnel:
            tunnel.stop()
        LOG.info("daemon stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
