//
//  Controls.swift
//  Xpad — the touch primitives every layout is built from.
//

import SwiftUI
import UIKit

// MARK: - Haptics

enum Haptics {
    private static let light = UIImpactFeedbackGenerator(style: .light)
    private static let rigid = UIImpactFeedbackGenerator(style: .rigid)

    static var enabled = true

    static func prepare() {
        light.prepare()
        rigid.prepare()
    }

    static func tap() {
        guard enabled else { return }
        light.impactOccurred(intensity: 0.7)
    }

    static func firm() {
        guard enabled else { return }
        rigid.impactOccurred(intensity: 0.9)
    }
}

// MARK: - Thumbstick

struct ThumbStick: View {
    let radius: CGFloat
    let accent: Color
    let onMove: (Double, Double) -> Void
    let onClick: (Bool) -> Void

    @State private var offset: CGSize = .zero
    @State private var active = false

    private var knob: CGFloat { radius * 0.82 }

    var body: some View {
        ZStack {
            Circle()
                .fill(Color.white.opacity(0.05))
                .overlay(Circle().stroke(Color.white.opacity(0.12), lineWidth: 1.5))
                .frame(width: radius * 2, height: radius * 2)

            Circle()
                .fill(active ? accent.opacity(0.55) : Color.white.opacity(0.22))
                .overlay(Circle().stroke(Color.white.opacity(0.25), lineWidth: 1))
                .frame(width: knob, height: knob)
                .offset(offset)
                .animation(active ? nil : .spring(response: 0.18, dampingFraction: 0.7),
                           value: offset)
        }
        .contentShape(Circle())
        .gesture(dragGesture)
        .simultaneousGesture(clickGesture)
        .accessibilityLabel("Thumbstick")
    }

    private var dragGesture: some Gesture {
        DragGesture(minimumDistance: 0)
            .onChanged { value in
                if !active {
                    active = true
                    Haptics.tap()
                }
                var dx = value.translation.width
                var dy = value.translation.height
                let magnitude = (dx * dx + dy * dy).squareRoot()
                if magnitude > radius {
                    dx *= radius / magnitude
                    dy *= radius / magnitude
                }
                offset = CGSize(width: dx, height: dy)
                // screen Y grows downward; gamepad Y grows upward
                onMove(Double(dx / radius), Double(-dy / radius))
            }
            .onEnded { _ in
                active = false
                offset = .zero
                onMove(0, 0)
            }
    }

    private var clickGesture: some Gesture {
        LongPressGesture(minimumDuration: 0.3)
            .onEnded { _ in
                Haptics.firm()
                onClick(true)
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.09) {
                    onClick(false)
                }
            }
    }
}

// MARK: - Round hold button

struct HoldButton: View {
    let label: String
    let tint: Color
    let diameter: CGFloat
    let glyphScale: CGFloat
    let onChange: (Bool) -> Void

    @State private var down = false

    var body: some View {
        Text(label)
            .font(.system(size: diameter * glyphScale, weight: .heavy, design: .rounded))
            .foregroundColor(down ? .black : .white)
            .frame(width: diameter, height: diameter)
            .background(
                Circle()
                    .fill(down ? tint : tint.opacity(0.18))
                    .overlay(Circle().stroke(tint.opacity(0.65), lineWidth: 1.5))
            )
            .scaleEffect(down ? 0.94 : 1.0)
            .animation(.easeOut(duration: 0.06), value: down)
            .contentShape(Circle())
            .gesture(pressGesture)
            .accessibilityLabel(label)
    }

    private var pressGesture: some Gesture {
        DragGesture(minimumDistance: 0)
            .onChanged { _ in
                guard !down else { return }
                down = true
                Haptics.tap()
                onChange(true)
            }
            .onEnded { _ in
                down = false
                onChange(false)
            }
    }
}

// MARK: - Shoulder / trigger bar

struct BarButton: View {
    let label: String
    let tint: Color
    let width: CGFloat
    let height: CGFloat
    /// Analog bars report 0...1 travel; digital bars report a plain on/off.
    let analog: Bool
    let onChange: (Double) -> Void

    @State private var travel: Double = 0

    var body: some View {
        ZStack(alignment: .bottom) {
            RoundedRectangle(cornerRadius: height * 0.34, style: .continuous)
                .fill(tint.opacity(0.15))
                .overlay(
                    RoundedRectangle(cornerRadius: height * 0.34, style: .continuous)
                        .stroke(tint.opacity(0.6), lineWidth: 1.5)
                )

            if analog {
                RoundedRectangle(cornerRadius: height * 0.34, style: .continuous)
                    .fill(tint.opacity(0.75))
                    .frame(height: max(0, height * CGFloat(travel)))
                    .animation(.linear(duration: 0.05), value: travel)
            } else if travel > 0 {
                RoundedRectangle(cornerRadius: height * 0.34, style: .continuous)
                    .fill(tint.opacity(0.75))
            }

            Text(label)
                .font(.system(size: height * 0.38, weight: .heavy, design: .rounded))
                .foregroundColor(.white)
                .frame(height: height)
        }
        .frame(width: width, height: height)
        .contentShape(Rectangle())
        .gesture(
            DragGesture(minimumDistance: 0)
                .onChanged { value in
                    let newTravel: Double
                    if analog {
                        // Slide up the bar for partial pull; a plain tap is full.
                        let depth = 1.0 - Double(value.location.y / height)
                        newTravel = min(1.0, max(0.25, depth))
                    } else {
                        newTravel = 1.0
                    }
                    if travel == 0 { Haptics.tap() }
                    travel = newTravel
                    onChange(newTravel)
                }
                .onEnded { _ in
                    travel = 0
                    onChange(0)
                }
        )
        .accessibilityLabel(label)
    }
}

// MARK: - D-pad

struct DPad: View {
    let buttonSize: CGFloat
    let spacing: CGFloat
    let glyphScale: CGFloat
    let tint: Color
    let onChange: (Btn, Bool) -> Void

    var body: some View {
        VStack(spacing: spacing) {
            HoldButton(label: "▲", tint: tint, diameter: buttonSize,
                       glyphScale: glyphScale) { onChange(.dpadUp, $0) }
            HStack(spacing: spacing) {
                HoldButton(label: "◀", tint: tint, diameter: buttonSize,
                           glyphScale: glyphScale) { onChange(.dpadLeft, $0) }
                Color.clear.frame(width: buttonSize, height: buttonSize)
                HoldButton(label: "▶", tint: tint, diameter: buttonSize,
                           glyphScale: glyphScale) { onChange(.dpadRight, $0) }
            }
            HoldButton(label: "▼", tint: tint, diameter: buttonSize,
                       glyphScale: glyphScale) { onChange(.dpadDown, $0) }
        }
    }
}

// MARK: - Face cluster

struct FaceCluster: View {
    let preset: ControllerPreset
    let buttonSize: CGFloat
    let spacing: CGFloat
    let glyphScale: CGFloat
    let onChange: (Btn, Bool) -> Void

    var body: some View {
        let cluster = preset.faceCluster
        VStack(spacing: spacing) {
            HoldButton(label: cluster.top.label, tint: cluster.top.tint,
                       diameter: buttonSize, glyphScale: glyphScale) {
                onChange(cluster.top.mask, $0)
            }
            HStack(spacing: spacing) {
                HoldButton(label: cluster.left.label, tint: cluster.left.tint,
                           diameter: buttonSize, glyphScale: glyphScale) {
                    onChange(cluster.left.mask, $0)
                }
                Color.clear.frame(width: buttonSize, height: buttonSize)
                HoldButton(label: cluster.right.label, tint: cluster.right.tint,
                           diameter: buttonSize, glyphScale: glyphScale) {
                    onChange(cluster.right.mask, $0)
                }
            }
            HoldButton(label: cluster.bottom.label, tint: cluster.bottom.tint,
                       diameter: buttonSize, glyphScale: glyphScale) {
                onChange(cluster.bottom.mask, $0)
            }
        }
    }
}
