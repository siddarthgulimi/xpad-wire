//
//  Protocol.swift
//  Xpad — wire format. Must stay byte-identical to pc/xpad_protocol.py
//

import Foundation

enum Wire {
    static let magic: [UInt8] = [0x4A, 0x58]   // "JX"
    static let version: UInt8 = 2
    static let frameSize = 16
    static let defaultPort: UInt16 = 7777
}

enum FrameType: UInt8 {
    case input = 0
    case hello = 1
    case ping  = 2
}

/// XInput-compatible masks. The phone always reports *semantics*, never glyphs:
/// `.a` means "bottom action / confirm" on every preset. Presets change the
/// artwork only, so muscle memory transfers and the PC never has to remap.
struct Btn: OptionSet {
    let rawValue: UInt16

    static let dpadUp        = Btn(rawValue: 0x0001)
    static let dpadDown      = Btn(rawValue: 0x0002)
    static let dpadLeft      = Btn(rawValue: 0x0004)
    static let dpadRight     = Btn(rawValue: 0x0008)
    static let start         = Btn(rawValue: 0x0010)
    static let back          = Btn(rawValue: 0x0020)
    static let leftThumb     = Btn(rawValue: 0x0040)
    static let rightThumb    = Btn(rawValue: 0x0080)
    static let leftShoulder  = Btn(rawValue: 0x0100)
    static let rightShoulder = Btn(rawValue: 0x0200)
    static let guide         = Btn(rawValue: 0x0400)
    static let a             = Btn(rawValue: 0x1000)
    static let b             = Btn(rawValue: 0x2000)
    static let x             = Btn(rawValue: 0x4000)
    static let y             = Btn(rawValue: 0x8000)
}

struct PadState {
    var buttons: Btn = []
    var lx: Int16 = 0
    var ly: Int16 = 0
    var rx: Int16 = 0
    var ry: Int16 = 0
    var lt: UInt8 = 0
    var rt: UInt8 = 0

    mutating func set(_ mask: Btn, _ down: Bool) {
        if down { buttons.insert(mask) } else { buttons.remove(mask) }
    }

    mutating func reset() {
        self = PadState()
    }
}

enum FrameCodec {
    /// Build a 16-byte frame. Field order must match FRAME_FMT on the PC.
    static func encode(type: FrameType,
                       buttons: UInt16,
                       lx: Int16, ly: Int16,
                       rx: Int16, ry: Int16,
                       lt: UInt8, rt: UInt8) -> Data {
        var data = Data(capacity: Wire.frameSize)
        data.append(contentsOf: Wire.magic)
        data.append(Wire.version)
        data.append(type.rawValue)
        appendLE(&data, buttons)
        appendLE(&data, UInt16(bitPattern: lx))
        appendLE(&data, UInt16(bitPattern: ly))
        appendLE(&data, UInt16(bitPattern: rx))
        appendLE(&data, UInt16(bitPattern: ry))
        data.append(lt)
        data.append(rt)
        assert(data.count == Wire.frameSize, "frame must be 16 bytes")
        return data
    }

    static func input(_ state: PadState) -> Data {
        encode(type: .input,
               buttons: state.buttons.rawValue,
               lx: state.lx, ly: state.ly,
               rx: state.rx, ry: state.ry,
               lt: state.lt, rt: state.rt)
    }

    /// HELLO reuses the input fields: buttons = preset id, ly = device model id.
    static func hello(preset: ControllerPreset, device: DeviceProfile) -> Data {
        encode(type: .hello,
               buttons: UInt16(preset.wireID),
               lx: 0, ly: Int16(device.wireID),
               rx: 0, ry: 0, lt: 0, rt: 0)
    }

    static func ping() -> Data {
        encode(type: .ping, buttons: 0, lx: 0, ly: 0, rx: 0, ry: 0, lt: 0, rt: 0)
    }

    private static func appendLE(_ data: inout Data, _ value: UInt16) {
        data.append(UInt8(value & 0x00FF))
        data.append(UInt8((value & 0xFF00) >> 8))
    }
}

/// Convert a normalised -1...1 value into the wire's Int16 axis range.
@inline(__always)
func axisInt16(_ value: Double) -> Int16 {
    Int16(max(-32767, min(32767, (value * 32767).rounded())))
}

/// Convert a normalised 0...1 value into the wire's UInt8 trigger range.
@inline(__always)
func triggerUInt8(_ value: Double) -> UInt8 {
    UInt8(max(0, min(255, (value * 255).rounded())))
}
