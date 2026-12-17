//
//  DeviceProfile.swift
//  Xpad — per-device layout metrics.
//
//  Four profiles cover every current iPhone plus iPad. Hardware identifiers are
//  matched first; if a model is newer than this table, the profile falls back to
//  the landscape screen width, so an unknown device still lays out sensibly.
//

import SwiftUI
import UIKit

enum DeviceProfile: String, CaseIterable, Identifiable {
    case compact   = "iPhone SE / mini"
    case standard  = "iPhone 15 / 15 Pro"
    case large     = "iPhone 15 Plus / Pro Max"
    case pad       = "iPad"

    var id: String { rawValue }

    /// Must match DEVICE_NAMES in pc/xpad_protocol.py
    var wireID: Int {
        switch self {
        case .compact:  return 1
        case .standard: return 2
        case .large:    return 3
        case .pad:      return 4
        }
    }

    // MARK: layout metrics

    /// Radius of the thumbstick well.
    var stickRadius: CGFloat {
        switch self {
        case .compact:  return 52
        case .standard: return 64
        case .large:    return 72
        case .pad:      return 92
        }
    }

    /// Diameter of a face button (A/B/X/Y).
    var faceButtonSize: CGFloat {
        switch self {
        case .compact:  return 48
        case .standard: return 58
        case .large:    return 64
        case .pad:      return 78
        }
    }

    var dpadButtonSize: CGFloat { faceButtonSize * 0.84 }
    var shoulderWidth: CGFloat { faceButtonSize * 1.9 }
    var shoulderHeight: CGFloat { faceButtonSize * 0.78 }
    var systemButtonSize: CGFloat { faceButtonSize * 0.68 }

    /// Outer padding so controls clear the Dynamic Island / home indicator.
    var edgeInset: CGFloat {
        switch self {
        case .compact:  return 16
        case .standard: return 24
        case .large:    return 28
        case .pad:      return 52
        }
    }

    var clusterSpacing: CGFloat {
        switch self {
        case .compact:  return 3
        case .standard: return 5
        case .large:    return 6
        case .pad:      return 10
        }
    }

    var glyphScale: CGFloat {
        switch self {
        case .compact:  return 0.34
        case .standard: return 0.36
        case .large:    return 0.37
        case .pad:      return 0.38
        }
    }

    // MARK: detection

    /// Raw hardware identifier, e.g. "iPhone16,1".
    static var hardwareIdentifier: String {
        var info = utsname()
        uname(&info)
        return withUnsafePointer(to: &info.machine) { pointer in
            pointer.withMemoryRebound(to: CChar.self,
                                      capacity: MemoryLayout.size(ofValue: info.machine)) {
                String(validatingUTF8: $0) ?? "unknown"
            }
        }
    }

    private static let identifierTable: [String: DeviceProfile] = [
        // compact — 4.7" / 5.4" class
        "iPhone8,4": .compact,   // SE 1st gen
        "iPhone12,8": .compact,  // SE 2nd gen
        "iPhone14,6": .compact,  // SE 3rd gen
        "iPhone13,1": .compact,  // 12 mini
        "iPhone14,4": .compact,  // 13 mini

        // standard — 6.1" class
        "iPhone13,2": .standard, // 12
        "iPhone13,3": .standard, // 12 Pro
        "iPhone14,5": .standard, // 13
        "iPhone14,2": .standard, // 13 Pro
        "iPhone14,7": .standard, // 14
        "iPhone15,2": .standard, // 14 Pro
        "iPhone15,4": .standard, // 15
        "iPhone16,1": .standard, // 15 Pro
        "iPhone17,3": .standard, // 16
        "iPhone17,1": .standard, // 16 Pro

        // large — 6.7" / 6.9" class
        "iPhone13,4": .large,    // 12 Pro Max
        "iPhone14,3": .large,    // 13 Pro Max
        "iPhone14,8": .large,    // 14 Plus
        "iPhone15,3": .large,    // 14 Pro Max
        "iPhone15,5": .large,    // 15 Plus
        "iPhone16,2": .large,    // 15 Pro Max
        "iPhone17,4": .large,    // 16 Plus
        "iPhone17,2": .large,    // 16 Pro Max
    ]

    /// Best-effort profile for the device this build is running on.
    static func detect() -> DeviceProfile {
        let identifier = hardwareIdentifier

        if UIDevice.current.userInterfaceIdiom == .pad { return .pad }
        if identifier.hasPrefix("iPad") { return .pad }
        if let known = identifierTable[identifier] { return known }

        // Simulator reports the host arch; read the real model from the env.
        if let simulated = ProcessInfo.processInfo
            .environment["SIMULATOR_MODEL_IDENTIFIER"],
           let known = identifierTable[simulated] {
            return known
        }

        // Unknown hardware: fall back to the long edge of the screen.
        let bounds = UIScreen.main.nativeBounds.size
        let longEdge = max(bounds.width, bounds.height) / UIScreen.main.nativeScale
        switch longEdge {
        case ..<700:   return .compact
        case ..<860:   return .standard
        case ..<1100:  return .large
        default:       return .pad
        }
    }
}
