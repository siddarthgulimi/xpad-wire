//
//  ContentView.swift
//  Xpad — the pad itself.
//

import SwiftUI
import UIKit

struct ContentView: View {
    @StateObject private var server = PadServer()
    @State private var showSettings = false
    @AppStorage("preset") private var storedPreset = ControllerPreset.xbox.rawValue
    @AppStorage("haptics") private var hapticsEnabled = true
    @AppStorage("sendRate") private var sendRate = 125
    @Environment(\.scenePhase) private var scenePhase

    private var device: DeviceProfile { server.device }

    var body: some View {
        ZStack {
            background
            VStack(spacing: 0) {
                statusBar
                shoulderRow
                Spacer(minLength: 0)
                mainRow
            }
            .padding(.horizontal, device.edgeInset)
            .padding(.vertical, device.edgeInset * 0.45)
        }
        .statusBarHidden(true)
        .persistentSystemOverlays(.hidden)
        .sheet(isPresented: $showSettings) {
            SettingsView(server: server,
                         hapticsEnabled: $hapticsEnabled,
                         sendRate: $sendRate)
        }
        .onAppear(perform: bootstrap)
        .onDisappear { server.stop() }
        .onChange(of: scenePhase) { phase in
            // iOS suspends sockets in the background; drop everything cleanly
            // so the PC watchdog neutralizes the pad instead of sticking a key.
            switch phase {
            case .active:
                server.start()
            case .inactive, .background:
                server.releaseEverything()
            @unknown default:
                break
            }
        }
        .onChange(of: hapticsEnabled) { Haptics.enabled = $0 }
        .onChange(of: sendRate) { server.sendRate = $0 }
        .onChange(of: server.preset) { storedPreset = $0.rawValue }
    }

    private func bootstrap() {
        Haptics.enabled = hapticsEnabled
        Haptics.prepare()
        UIApplication.shared.isIdleTimerDisabled = true
        server.preset = ControllerPreset(rawValue: storedPreset) ?? .xbox
        server.sendRate = sendRate
        server.start()
    }

    // MARK: sections

    private var background: some View {
        LinearGradient(
            colors: [Color(white: 0.05), Color(white: 0.02)],
            startPoint: .top, endPoint: .bottom
        )
        .ignoresSafeArea()
    }

    private var statusBar: some View {
        HStack(spacing: 10) {
            Circle()
                .fill(server.status.isLive ? Color.green : Color.orange)
                .frame(width: 9, height: 9)
            Text(server.status.text)
                .font(.system(size: 12, weight: .medium, design: .monospaced))
                .foregroundColor(.gray)
                .lineLimit(1)

            if server.status.isLive {
                Text("\(server.framesPerSecond) Hz")
                    .font(.system(size: 12, design: .monospaced))
                    .foregroundColor(.gray.opacity(0.7))
            }

            Spacer()

            Text(server.preset.rawValue.uppercased())
                .font(.system(size: 11, weight: .bold, design: .rounded))
                .padding(.horizontal, 8).padding(.vertical, 3)
                .background(Capsule().fill(server.preset.accent.opacity(0.25)))
                .foregroundColor(server.preset.accent)

            HoldButton(label: server.preset.backLabel,
                       tint: .gray,
                       diameter: device.systemButtonSize,
                       glyphScale: 0.26) { press(.back, $0) }

            HoldButton(label: server.preset.startLabel,
                       tint: .gray,
                       diameter: device.systemButtonSize,
                       glyphScale: 0.26) { press(.start, $0) }

            Button {
                showSettings = true
            } label: {
                Image(systemName: "gearshape.fill")
                    .font(.system(size: device.systemButtonSize * 0.42))
                    .foregroundColor(.gray)
                    .frame(width: device.systemButtonSize,
                           height: device.systemButtonSize)
            }
        }
        .padding(.bottom, device.clusterSpacing * 2)
    }

    private var shoulderRow: some View {
        HStack(spacing: device.clusterSpacing * 2) {
            BarButton(label: server.preset.leftTriggerLabel,
                      tint: server.preset.accent,
                      width: device.shoulderWidth,
                      height: device.shoulderHeight,
                      analog: true) { value in
                server.mutate { $0.lt = triggerUInt8(value) }
            }
            BarButton(label: server.preset.leftShoulderLabel,
                      tint: .white,
                      width: device.shoulderWidth,
                      height: device.shoulderHeight,
                      analog: false) { value in
                server.mutate { $0.set(.leftShoulder, value > 0) }
            }

            Spacer()

            BarButton(label: server.preset.rightShoulderLabel,
                      tint: .white,
                      width: device.shoulderWidth,
                      height: device.shoulderHeight,
                      analog: false) { value in
                server.mutate { $0.set(.rightShoulder, value > 0) }
            }
            BarButton(label: server.preset.rightTriggerLabel,
                      tint: server.preset.accent,
                      width: device.shoulderWidth,
                      height: device.shoulderHeight,
                      analog: true) { value in
                server.mutate { $0.rt = triggerUInt8(value) }
            }
        }
    }

    private var mainRow: some View {
        HStack(alignment: .center, spacing: 0) {
            ThumbStick(radius: device.stickRadius,
                       accent: server.preset.accent,
                       onMove: { x, y in
                           server.mutate { $0.lx = axisInt16(x); $0.ly = axisInt16(y) }
                       },
                       onClick: { press(.leftThumb, $0) })

            Spacer(minLength: device.clusterSpacing * 2)

            DPad(buttonSize: device.dpadButtonSize,
                 spacing: device.clusterSpacing,
                 glyphScale: device.glyphScale,
                 tint: .white,
                 onChange: press)

            Spacer(minLength: device.clusterSpacing * 2)

            FaceCluster(preset: server.preset,
                        buttonSize: device.faceButtonSize,
                        spacing: device.clusterSpacing,
                        glyphScale: device.glyphScale,
                        onChange: press)

            Spacer(minLength: device.clusterSpacing * 2)

            ThumbStick(radius: device.stickRadius,
                       accent: server.preset.accent,
                       onMove: { x, y in
                           server.mutate { $0.rx = axisInt16(x); $0.ry = axisInt16(y) }
                       },
                       onClick: { press(.rightThumb, $0) })
        }
    }

    private func press(_ mask: Btn, _ down: Bool) {
        server.mutate { $0.set(mask, down) }
    }
}

// MARK: - Settings

struct SettingsView: View {
    @ObservedObject var server: PadServer
    @Binding var hapticsEnabled: Bool
    @Binding var sendRate: Int
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            Form {
                Section("Controller preset") {
                    Picker("Preset", selection: $server.preset) {
                        ForEach(ControllerPreset.allCases) { preset in
                            Text(preset.rawValue).tag(preset)
                        }
                    }
                    .pickerStyle(.segmented)

                    LabeledContent("PC sees", value: server.preset.emulatedDevice)
                }

                Section("Connection") {
                    LabeledContent("Status", value: server.status.text)
                    LabeledContent("Frame rate", value: "\(server.framesPerSecond) Hz")
                    Picker("Send rate", selection: $sendRate) {
                        Text("60 Hz").tag(60)
                        Text("125 Hz").tag(125)
                        Text("250 Hz").tag(250)
                    }
                }

                Section("Device") {
                    LabeledContent("Profile", value: server.device.rawValue)
                    LabeledContent("Hardware",
                                   value: DeviceProfile.hardwareIdentifier)
                }

                Section("Feel") {
                    Toggle("Haptic feedback", isOn: $hapticsEnabled)
                }

                Section {
                    Text("Keep this app in the foreground while playing. "
                         + "iOS suspends the socket in the background and the "
                         + "PC will neutralize the pad after 750 ms.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
            }
            .navigationTitle("Xpad")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done") { dismiss() }
                }
            }
        }
    }
}

// MARK: - Entry point

@main
struct XpadApp: App {
    var body: some Scene {
        WindowGroup {
            ContentView()
                .preferredColorScheme(.dark)
        }
    }
}

#Preview("iPhone 15 — Xbox") {
    ContentView()
}
