//
//  ControllerPreset.swift
//  Xpad — three controller skins.
//
//  A preset changes what the player SEES and which virtual device the PC
//  creates. It never changes what a press MEANS: the bottom action button is
//  always Btn.a on the wire, whether it is drawn as A, ✕ or B.
//

import SwiftUI

struct FaceGlyph {
    let label: String
    let tint: Color
    let mask: Btn
}

enum ControllerPreset: String, CaseIterable, Identifiable, Codable {
    case xbox        = "Xbox"
    case playstation = "PlayStation"
    case nintendo    = "Switch Pro"

    var id: String { rawValue }

    /// Must match PRESET_* in pc/xpad_protocol.py
    var wireID: Int {
        switch self {
        case .xbox:        return 0
        case .playstation: return 1
        case .nintendo:    return 2
        }
    }

    var emulatedDevice: String {
        switch self {
        case .playstation: return "DualShock 4"
        default:           return "Xbox 360 (XInput)"
        }
    }

    var accent: Color {
        switch self {
        case .xbox:        return Color(red: 0.06, green: 0.73, blue: 0.31)
        case .playstation: return Color(red: 0.18, green: 0.44, blue: 0.94)
        case .nintendo:    return Color(red: 0.90, green: 0.18, blue: 0.18)
        }
    }

    /// Face cluster, ordered top / left / right / bottom.
    /// Note the Switch layout swaps the physical positions of A/B and X/Y,
    /// which is exactly why the glyph is decoupled from the mask.
    var faceTop: FaceGlyph {
        switch self {
        case .xbox:        return FaceGlyph(label: "Y", tint: .yellow, mask: .y)
        case .playstation: return FaceGlyph(label: "▲", tint: .green, mask: .y)
        case .nintendo:    return FaceGlyph(label: "X", tint: .white, mask: .y)
        }
    }

    var faceLeft: FaceGlyph {
        switch self {
        case .xbox:        return FaceGlyph(label: "X", tint: .blue, mask: .x)
        case .playstation: return FaceGlyph(label: "■", tint: .pink, mask: .x)
        case .nintendo:    return FaceGlyph(label: "Y", tint: .white, mask: .x)
        }
    }

    var faceRight: FaceGlyph {
        switch self {
        case .xbox:        return FaceGlyph(label: "B", tint: .red, mask: .b)
        case .playstation: return FaceGlyph(label: "●", tint: .red, mask: .b)
        case .nintendo:    return FaceGlyph(label: "A", tint: .white, mask: .b)
        }
    }

    var faceBottom: FaceGlyph {
        switch self {
        case .xbox:        return FaceGlyph(label: "A", tint: .green, mask: .a)
        case .playstation: return FaceGlyph(label: "✕", tint: .cyan, mask: .a)
        case .nintendo:    return FaceGlyph(label: "B", tint: .white, mask: .a)
        }
    }

    var leftShoulderLabel: String {
        switch self {
        case .xbox:        return "LB"
        case .playstation: return "L1"
        case .nintendo:    return "L"
        }
    }

    var rightShoulderLabel: String {
        switch self {
        case .xbox:        return "RB"
        case .playstation: return "R1"
        case .nintendo:    return "R"
        }
    }

    var leftTriggerLabel: String {
        switch self {
        case .xbox:        return "LT"
        case .playstation: return "L2"
        case .nintendo:    return "ZL"
        }
    }

    var rightTriggerLabel: String {
        switch self {
        case .xbox:        return "RT"
        case .playstation: return "R2"
        case .nintendo:    return "ZR"
        }
    }

    var startLabel: String {
        switch self {
        case .xbox:        return "MENU"
        case .playstation: return "OPT"
        case .nintendo:    return "+"
        }
    }

    var backLabel: String {
        switch self {
        case .xbox:        return "VIEW"
        case .playstation: return "SHARE"
        case .nintendo:    return "−"
        }
    }

    /// Face buttons in the order the layout draws them.
    var faceCluster: (top: FaceGlyph, left: FaceGlyph,
                      right: FaceGlyph, bottom: FaceGlyph) {
        (faceTop, faceLeft, faceRight, faceBottom)
    }
}
