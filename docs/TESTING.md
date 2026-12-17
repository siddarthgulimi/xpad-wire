# Testing Xpad

Four levels, in order. Each one isolates a different failure surface, so when
something breaks you know exactly which half is at fault. Levels 1 and 2 need
no iPhone, no cable and no Mac.

---

## Level 1 — Unit tests (no hardware, no driver)

```bash
cd pc
python -m unittest discover tests -v
```

Expected: `Ran 20 tests ... OK`. This covers the frame codec, magic/length
rejection, range validation, the deadzone rescale curve, stick swap, Y
inversion and config precedence.

If a test fails here, the wire format or the axis maths is wrong and nothing
downstream is worth debugging yet.

---

## Level 2 — Mock device end-to-end (no hardware, no driver)

The mock stands in for the phone: it listens on port 7777 exactly the way the
iOS app does, sends a HELLO frame, then streams synthetic input.

**Terminal 1**

```bash
cd pc
python tools/mock_device.py --preset xbox --pattern sweep --rate 125
```

**Terminal 2**

```bash
cd pc
python xpad_daemon.py --dry-run --verbose
```

You should see the handshake, then a live readout:

```
handshake: proto v2, preset=xbox, device=iphone-standard
preset active: xbox -> dry-run
BTN=-    L=(+0.98,+0.17) R=(-0.72,+0.68) LT= 131 RT= 249
```

Patterns to try:

| Pattern | What it proves |
|---|---|
| `sweep` | Both sticks and both triggers move through their full range |
| `buttons` | Every one of the 15 masks maps to the right name |
| `idle` | Connection stays up with no input |
| `stress` | Throughput; run with `--rate 750` and watch the `Hz` debug line |

Preset switching:

```bash
python tools/mock_device.py --preset playstation --once
python tools/mock_device.py --preset nintendo --device iphone-large --once
```

The daemon should log `preset active: playstation -> ds4` and rebuild the
backend. Confirm `--force-preset xbox` overrides it.

Watchdog check: start the mock with `--pattern idle --duration 3`, then kill it.
The daemon must log `peer closed the connection`, neutralize, and go back to
retrying — never leave a button held.

---

## Level 3 — Real driver, mock input (Windows, no iPhone)

Drop `--dry-run` while still using the mock. This exercises ViGEmBus for real.

```bash
python tools/mock_device.py --pattern sweep --rate 125
python xpad_daemon.py --verbose
```

Then:

- `Win+R` → `joy.cpl` → "Xbox 360 Controller for Windows" should be listed.
  Open **Properties** and watch the axes move on their own.
- Or open <https://hardwaretester.com/gamepad> in a browser for a live view of
  every axis and button.
- Switch the mock to `--preset playstation` and confirm Windows now enumerates
  a **Wireless Controller** (DualShock 4) instead.

If `joy.cpl` shows nothing, ViGEmBus is not installed or the daemon exited with
code 3 — check the log.

---

## Level 4 — Real phone over the cable

1. Plug the iPhone in with USB-C and tap **Trust This Computer**.
2. Confirm the tunnel independently, before involving the daemon:
   ```bash
   iproxy 7777 7777
   ```
   Leave it running. In another terminal:
   ```bash
   python -c "import socket;s=socket.create_connection(('127.0.0.1',7777),3);print('tunnel ok');s.close()"
   ```
   If this refuses, the problem is usbmuxd/iproxy — not this project. Reinstall
   Apple Devices or iTunes and re-trust the phone.
3. Open Xpad on the phone. The status line should read `Listening on 7777`.
4. Start the daemon (`--spawn-iproxy` if you skipped step 2):
   ```bash
   python xpad_daemon.py --verbose
   ```
   The phone status flips to `PC connected` and shows a live `Hz` counter.
5. Press every control once while watching the daemon's debug output, then
   confirm in `joy.cpl` or hardwaretester.com.
6. Launch the game.

### Latency sanity check

With `--verbose`, the daemon prints an achieved frame rate every 2 seconds. At
the default 125 Hz send rate you should see roughly `125 Hz | dropped=0`. Any
sustained `dropped` count means frame corruption — usually a cable fault, since
the codec itself is covered by level 1.

---

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `virtual pad unavailable` (exit 3) | ViGEmBus missing | Install the driver, or use `--dry-run` |
| `iproxy exited immediately` (exit 4) | Phone not plugged in or not trusted | Re-plug, tap Trust, re-run |
| `iproxy not found` | libimobiledevice not on PATH | Pass `--iproxy-path C:\...\iproxy.exe` |
| Connects, then `no input for 750 ms` | App went to background | Keep Xpad in the foreground; disable auto-lock |
| Buttons work, sticks drift | Touch calibration | Raise `--deadzone` to 0.10–0.15 |
| Camera moves the wrong way | Axis convention | Add `--invert-y` |
| Game ignores the pad | Game wants DirectInput | Try `--force-preset playstation` (DS4 enumerates as DirectInput) |
| Phone status stuck on `Listening` | Daemon can't reach the tunnel | Confirm step 2 of level 4 first |
