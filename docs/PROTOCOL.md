# Xpad wire protocol v2

Fixed 16-byte little-endian frames, no padding, no length prefix. A fixed size
is deliberate: resynchronisation after a partial read is a byte-scan for the
magic followed by a 14-byte read, with no state to unwind.

```
offset  size  field    notes
0       2     magic    0x4A 0x58  ("JX")
2       1     version  2
3       1     ftype    0=INPUT  1=HELLO  2=PING
4       2     buttons  uint16 bitmask  (preset id on HELLO)
6       2     lx       int16  -32768..32767  (flags on HELLO)
8       2     ly       int16  (device model id on HELLO)
10      2     rx       int16
12      2     ry       int16
14      1     lt       uint8 0..255
15      1     rt       uint8 0..255
```

Python format string: `"<2sBBHhhhhBB"`.

## Button masks

XInput-compatible, so the Xbox backend needs no translation table beyond an
enum lookup.

```
0x0001 DPAD_UP        0x0080 RIGHT_THUMB
0x0002 DPAD_DOWN      0x0100 LEFT_SHOULDER
0x0004 DPAD_LEFT      0x0200 RIGHT_SHOULDER
0x0008 DPAD_RIGHT     0x0400 GUIDE
0x0010 START          0x1000 A
0x0020 BACK           0x2000 B
0x0040 LEFT_THUMB     0x4000 X
                      0x8000 Y
```

Masks are **semantic**. `A` means bottom-action/confirm on every preset. A
PlayStation skin draws `✕` over the same mask; a Switch skin draws `B` over it.
Presets therefore never require a remap on the PC.

## Axis conventions

- `x` grows right, `y` grows **up** (opposite of screen coordinates; the client
  negates before sending).
- `-32768` is accepted on the wire but clients should clamp to `-32767` so the
  range stays symmetric.
- Triggers are unsigned 0..255. Analog pull is supported; a plain tap should
  send 255.

## Sequence

1. Client accepts a TCP connection.
2. Client immediately sends **HELLO** with its preset and device model.
3. Client streams **INPUT** at a fixed rate (60/125/250 Hz), state-complete
   every frame — there are no deltas, so a dropped frame is self-healing.
4. Client re-sends **HELLO** whenever the user changes preset. The daemon
   rebuilds its virtual device on the spot.
5. **PING** is reserved for keep-alive on idle links; the daemon ignores it.

## Preset ids

```
0 xbox         -> daemon creates a virtual Xbox 360 pad
1 playstation  -> daemon creates a virtual DualShock 4
2 switch       -> daemon creates a virtual Xbox 360 pad (glyphs differ only)
```

## Device model ids

```
0 unknown   1 iphone-compact   2 iphone-standard   3 iphone-large   4 ipad
```

Informational. The daemon logs it; it does not change behaviour.

## Porting a new client

Implement three things and any platform works — Android, a second phone, a
microcontroller:

1. Listen on TCP 7777 (or connect out, if your transport reverses the roles).
2. Send one HELLO.
3. Send 16-byte INPUT frames at a steady rate.

`pc/tools/mock_device.py` is a 150-line reference client. Validate against
`pc/tests/test_protocol.py` before trusting the bytes.
