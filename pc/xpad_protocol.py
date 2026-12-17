#!/usr/bin/env python3
"""
xpad_protocol.py — wire format shared by the daemon, the mock device and tests.

Frame layout (fixed 16 bytes, little-endian, no padding):

    offset  size  field
    0       2     magic   b"JX"
    2       1     version protocol version (currently 2)
    3       1     ftype   0 = INPUT, 1 = HELLO, 2 = PING
    4       2     buttons uint16 bitmask (XInput-compatible), or preset id on HELLO
    6       2     lx      int16  -32768..32767, or flags on HELLO
    8       2     ly      int16, or device model id on HELLO
    10      2     rx      int16
    12      2     ry      int16
    14      1     lt      uint8 0..255
    15      1     rt      uint8 0..255

Fixed frame size is deliberate: it makes byte-level resynchronisation after a
partial read trivial (scan forward for MAGIC, read the remaining 14 bytes).
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

MAGIC = b"JX"
PROTO_VERSION = 2

FRAME_FMT = "<2sBBHhhhhBB"
FRAME_SIZE = struct.calcsize(FRAME_FMT)
assert FRAME_SIZE == 16, f"frame must be 16 bytes, got {FRAME_SIZE}"

# Frame types
FT_INPUT = 0
FT_HELLO = 1
FT_PING = 2

# Controller presets (chosen on the phone, announced in the HELLO frame)
PRESET_XBOX = 0
PRESET_PLAYSTATION = 1
PRESET_SWITCH = 2

PRESET_NAMES = {
    PRESET_XBOX: "xbox",
    PRESET_PLAYSTATION: "playstation",
    PRESET_SWITCH: "switch",
}
PRESET_IDS = {v: k for k, v in PRESET_NAMES.items()}

# Device model ids reported by the phone (informational / telemetry only)
DEVICE_NAMES = {
    0: "unknown",
    1: "iphone-compact",      # iPhone SE / 13 mini class
    2: "iphone-standard",     # iPhone 14 / 15 / 15 Pro / 16 class
    3: "iphone-large",        # iPhone 15 Plus / 15 Pro Max / 16 Pro Max class
    4: "ipad",
}

# XInput-compatible button masks. The phone always sends *semantic* masks
# (A = bottom action = confirm) regardless of preset, so no remap is needed
# on this side — presets only change on-screen glyphs and the emulated device.
BTN_DPAD_UP = 0x0001
BTN_DPAD_DOWN = 0x0002
BTN_DPAD_LEFT = 0x0004
BTN_DPAD_RIGHT = 0x0008
BTN_START = 0x0010
BTN_BACK = 0x0020
BTN_LEFT_THUMB = 0x0040
BTN_RIGHT_THUMB = 0x0080
BTN_LEFT_SHOULDER = 0x0100
BTN_RIGHT_SHOULDER = 0x0200
BTN_GUIDE = 0x0400
BTN_A = 0x1000
BTN_B = 0x2000
BTN_X = 0x4000
BTN_Y = 0x8000

BUTTON_NAMES = {
    BTN_DPAD_UP: "DUP",
    BTN_DPAD_DOWN: "DDOWN",
    BTN_DPAD_LEFT: "DLEFT",
    BTN_DPAD_RIGHT: "DRIGHT",
    BTN_START: "START",
    BTN_BACK: "BACK",
    BTN_LEFT_THUMB: "LS",
    BTN_RIGHT_THUMB: "RS",
    BTN_LEFT_SHOULDER: "LB",
    BTN_RIGHT_SHOULDER: "RB",
    BTN_GUIDE: "GUIDE",
    BTN_A: "A",
    BTN_B: "B",
    BTN_X: "X",
    BTN_Y: "Y",
}


class ProtocolError(ValueError):
    """Raised when a frame is structurally invalid."""


@dataclass
class Frame:
    ftype: int = FT_INPUT
    buttons: int = 0
    lx: int = 0
    ly: int = 0
    rx: int = 0
    ry: int = 0
    lt: int = 0
    rt: int = 0
    version: int = PROTO_VERSION

    # -- helpers ---------------------------------------------------------
    @property
    def preset(self) -> int:
        """Preset id, valid only on HELLO frames."""
        return self.buttons

    @property
    def device_model(self) -> int:
        """Device model id, valid only on HELLO frames."""
        return self.ly

    def pressed(self, mask: int) -> bool:
        return bool(self.buttons & mask)

    def button_list(self) -> list[str]:
        return [name for mask, name in BUTTON_NAMES.items() if self.buttons & mask]

    # -- codec -----------------------------------------------------------
    def pack(self) -> bytes:
        _check_i16("lx", self.lx)
        _check_i16("ly", self.ly)
        _check_i16("rx", self.rx)
        _check_i16("ry", self.ry)
        _check_u8("lt", self.lt)
        _check_u8("rt", self.rt)
        if not 0 <= self.buttons <= 0xFFFF:
            raise ProtocolError(f"buttons out of range: {self.buttons}")
        return struct.pack(
            FRAME_FMT,
            MAGIC,
            self.version,
            self.ftype,
            self.buttons,
            self.lx,
            self.ly,
            self.rx,
            self.ry,
            self.lt,
            self.rt,
        )

    @classmethod
    def unpack(cls, raw: bytes) -> "Frame":
        if len(raw) != FRAME_SIZE:
            raise ProtocolError(f"expected {FRAME_SIZE} bytes, got {len(raw)}")
        magic, version, ftype, buttons, lx, ly, rx, ry, lt, rt = struct.unpack(
            FRAME_FMT, raw
        )
        if magic != MAGIC:
            raise ProtocolError(f"bad magic {magic!r}")
        return cls(
            ftype=ftype,
            buttons=buttons,
            lx=lx,
            ly=ly,
            rx=rx,
            ry=ry,
            lt=lt,
            rt=rt,
            version=version,
        )


def hello_frame(preset: int, device_model: int = 0, flags: int = 0) -> bytes:
    """Build the handshake frame the phone sends immediately after connecting."""
    if preset not in PRESET_NAMES:
        raise ProtocolError(f"unknown preset id {preset}")
    return Frame(
        ftype=FT_HELLO, buttons=preset, lx=flags, ly=device_model
    ).pack()


def _check_i16(name: str, value: int) -> None:
    if not -32768 <= value <= 32767:
        raise ProtocolError(f"{name} out of int16 range: {value}")


def _check_u8(name: str, value: int) -> None:
    if not 0 <= value <= 255:
        raise ProtocolError(f"{name} out of uint8 range: {value}")


def to_float(value: int) -> float:
    """int16 axis -> -1.0..1.0"""
    return max(-1.0, value / 32767.0)


def trigger_to_float(value: int) -> float:
    """uint8 trigger -> 0.0..1.0"""
    return value / 255.0
