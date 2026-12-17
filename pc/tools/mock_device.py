#!/usr/bin/env python3
"""
mock_device.py — pretend to be the Xpad iOS app.

Opens a TCP listener on the same port iproxy would expose and streams
synthetic frames, so the whole PC pipeline can be tested with no iPhone,
no cable and no Xcode.

    # terminal 1
    python tools/mock_device.py --preset xbox --pattern sweep
    # terminal 2
    python xpad_daemon.py --dry-run --verbose

Patterns:
    sweep     both sticks trace a circle, triggers ramp
    buttons   every button pressed in turn, 400 ms each
    idle      neutral frames only (watchdog / connection test)
    stress    750 Hz random input, for throughput measurement
"""

from __future__ import annotations

import argparse
import logging
import math
import os
import random
import socket
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from xpad_protocol import (  # noqa: E402
    BUTTON_NAMES,
    DEVICE_NAMES,
    PRESET_IDS,
    Frame,
    hello_frame,
)

LOG = logging.getLogger("mock")


def frames_sweep(t):
    angle = t * 1.4
    f = Frame()
    f.lx = int(math.cos(angle) * 32000)
    f.ly = int(math.sin(angle) * 32000)
    f.rx = int(math.cos(-angle * 0.6) * 24000)
    f.ry = int(math.sin(-angle * 0.6) * 24000)
    f.lt = int((math.sin(t) * 0.5 + 0.5) * 255)
    f.rt = int((math.cos(t) * 0.5 + 0.5) * 255)
    return f


def frames_buttons(t):
    masks = sorted(BUTTON_NAMES)
    f = Frame()
    f.buttons = masks[int(t / 0.4) % len(masks)]
    return f


def frames_idle(_t):
    return Frame()


def frames_stress(_t):
    f = Frame()
    f.buttons = random.getrandbits(16) & 0xF7FF
    f.lx = random.randint(-32767, 32767)
    f.ly = random.randint(-32767, 32767)
    f.rx = random.randint(-32767, 32767)
    f.ry = random.randint(-32767, 32767)
    f.lt = random.randint(0, 255)
    f.rt = random.randint(0, 255)
    return f


PATTERNS = {
    "sweep": frames_sweep,
    "buttons": frames_buttons,
    "idle": frames_idle,
    "stress": frames_stress,
}


def serve(args):
    generator = PATTERNS[args.pattern]
    preset_id = PRESET_IDS[args.preset]
    device_id = next(k for k, v in DEVICE_NAMES.items() if v == args.device)

    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind((args.bind, args.port))
    listener.listen(1)
    LOG.info("mock device listening on %s:%d", args.bind, args.port)
    LOG.info("preset=%s device=%s pattern=%s rate=%d Hz",
             args.preset, args.device, args.pattern, args.rate)

    try:
        while True:
            conn, addr = listener.accept()
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            LOG.info("daemon connected from %s:%d", *addr)
            try:
                conn.sendall(hello_frame(preset_id, device_id))
                started = time.monotonic()
                interval = 1.0 / args.rate
                sent = 0
                next_tick = time.monotonic()
                while True:
                    now = time.monotonic()
                    if args.duration and now - started >= args.duration:
                        LOG.info("duration reached, closing")
                        break
                    conn.sendall(generator(now - started).pack())
                    sent += 1
                    next_tick += interval
                    sleep = next_tick - time.monotonic()
                    if sleep > 0:
                        time.sleep(sleep)
                    else:
                        next_tick = time.monotonic()
                LOG.info("sent %d frames in %.1fs", sent, time.monotonic() - started)
            except (BrokenPipeError, ConnectionResetError):
                LOG.info("daemon disconnected")
            finally:
                conn.close()
            if args.once:
                break
    finally:
        listener.close()


def main():
    ap = argparse.ArgumentParser(description="Fake Xpad iOS device.")
    ap.add_argument("--bind", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=7777)
    ap.add_argument("--preset", default="xbox", choices=sorted(PRESET_IDS))
    ap.add_argument("--device", default="iphone-standard",
                    choices=sorted(DEVICE_NAMES.values()))
    ap.add_argument("--pattern", default="sweep", choices=sorted(PATTERNS))
    ap.add_argument("--rate", type=int, default=125, help="frames per second")
    ap.add_argument("--duration", type=float, default=0.0,
                    help="seconds to stream, 0 = forever")
    ap.add_argument("--once", action="store_true", help="exit after one client")
    ap.add_argument("--verbose", "-v", action="store_true")
    args = ap.parse_args()

    if not 1 <= args.rate <= 1000:
        sys.stderr.write("--rate must be between 1 and 1000\n")
        return 2

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(message)s",
        datefmt="%H:%M:%S",
    )
    try:
        serve(args)
    except KeyboardInterrupt:
        LOG.info("stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
