# Xpad — wired iPhone game controller for PC

Turn an iPhone into a wired Xbox/PlayStation/Switch-style controller for Windows
games, using the USB-C cable as the transport. No Wi-Fi, no Bluetooth.

```
[iPhone app]  listens on TCP 7777 (on the device)
     |  USB-C cable, usbmuxd tunnel  (~2-4 ms)
[iproxy 7777 7777]  exposes it at 127.0.0.1:7777 on the PC
     |
[xpad_daemon.py]  ->  ViGEmBus  ->  virtual Xbox 360 / DualShock 4
     |
Any XInput/DirectInput game sees a real controller.
```

## Why it is built this way

iOS does not expose USB gadget mode, so an iPhone can never present itself to
Windows as a USB HID gamepad. What it *can* do is carry TCP over the same cable
through `usbmuxd`, the service iTunes uses. The phone becomes a TCP server, the
PC connects through it, and a virtual controller driver on the PC does the part
iOS cannot.

## What is included

| Path | What it is |
|---|---|
| `pc/xpad_protocol.py` | 16-byte wire format, shared by every PC component |
| `pc/xpad_daemon.py` | The bridge: tunnel, backends, watchdog, config, logging |
| `pc/tools/mock_device.py` | Fake phone — test the whole PC side with no iPhone |
| `pc/tests/test_protocol.py` | 20 unit tests (codec, deadzone maths, config) |
| `pc/run.bat` | Double-click launcher for Windows |
| `ios/XpadIOS/Sources/` | The SwiftUI app: protocol, presets, profiles, UI |
| `ios/project.yml` | XcodeGen spec — generates the `.xcodeproj` |
| `docs/TESTING.md` | Four test levels, from no-hardware to in-game |
| `docs/PROTOCOL.md` | Byte-level spec, for porting to Android or a new client |

## Device profiles

The layout resizes per hardware. Identifiers are matched first, screen size is
the fallback, so unknown future models still lay out correctly.

| Profile | Devices | Stick radius | Face button |
|---|---|---|---|
| `compact` | iPhone SE (1st–3rd), 12 mini, 13 mini | 52 pt | 48 pt |
| `standard` | iPhone 12–16 and their Pro models | 64 pt | 58 pt |
| `large` | iPhone 12–16 Plus / Pro Max | 72 pt | 64 pt |
| `pad` | every iPad | 92 pt | 78 pt |

## Controller presets

| Preset | Glyphs | PC creates |
|---|---|---|
| Xbox | A B X Y, LB/RB, LT/RT | Virtual Xbox 360 (XInput) |
| PlayStation | ✕ ● ■ ▲, L1/R1, L2/R2 | Virtual DualShock 4 |
| Switch Pro | Nintendo A/B and X/Y positions, L/R, ZL/ZR | Virtual Xbox 360 (XInput) |

The phone always transmits *semantics*, never glyphs: the bottom action button
is `BTN_A` on the wire whether it is drawn as `A`, `✕` or `B`. That means
switching presets never needs a remap on the PC and never breaks muscle memory.

---

## Setup — PC side

1. Install Python 3.9+.
2. Install the ViGEmBus driver: https://github.com/nefarius/ViGEmBus/releases
3. `cd pc && pip install -r requirements.txt`
4. Install **iTunes** or **Apple Devices** (registers the Apple Mobile Device
   Service, i.e. usbmuxd). Without it, USB transport will not work at all.
5. Get `iproxy.exe` — it ships with the libimobiledevice Windows builds. Put it
   on `PATH`, or pass `--iproxy-path`.

Verify the PC half works before you touch the phone:

```bash
cd pc
python -m unittest discover tests -v      # 20 tests, all should pass
python xpad_daemon.py --list-presets
```

## Setup — iOS side

You need a Mac with Xcode. A free Apple ID works; the build expires after 7 days
and must be re-installed from Xcode.

```bash
brew install xcodegen
cd ios
xcodegen generate
open XpadIOS.xcodeproj
```

In Xcode: select the `XpadIOS` target → Signing & Capabilities → pick your team
→ plug in the iPhone → Run. On the phone, approve the developer profile under
Settings → General → VPN & Device Management.

No Mac? The PC half still works standalone — see `docs/TESTING.md`, level 1.

## Run

```bash
# 1. plug the iPhone in, tap "Trust This Computer"
# 2. open Xpad on the phone and leave it in the foreground
cd pc
python xpad_daemon.py --spawn-iproxy --verbose
# 3. check Win+R -> joy.cpl  -> a controller should be listed
# 4. launch the game
```

## Useful flags

```
--dry-run                 log input instead of creating a virtual device
--force-preset xbox       ignore whatever the phone announces
--deadzone 0.10           radial deadzone, rescaled so travel is continuous
--invert-y                flip both vertical axes
--swap-sticks             swap left and right stick
--timeout-ms 500          watchdog before the pad is neutralized
--config config.json      load settings from a file (CLI flags still win)
--log-file xpad.log       tee output to a file
```

## Known limits

- Touchscreen sticks have no detent. Analog aiming will be worse than a real
  pad; this is a hardware limitation, not a tuning problem.
- The app must stay in the foreground. iOS suspends the socket otherwise; the
  watchdog then neutralizes the pad so nothing sticks down.
- Free-tier signing expires every 7 days.
- Rumble is one-way in this build — the PC's force-feedback output is not fed
  back to the phone's haptics yet.
