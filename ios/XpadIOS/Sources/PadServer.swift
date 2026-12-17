//
//  PadServer.swift
//  Xpad — listens on a TCP port so the PC can reach it through the USB cable.
//
//  usbmuxd forwards a PC-local port to a port ON THE DEVICE, which means the
//  phone is the server and the PC (iproxy -> daemon) is the client. iOS keeps
//  the socket alive only while the app is in the foreground, which is fine:
//  the controller is always on screen while playing.
//

import Foundation
import Network
import os

@MainActor
final class PadServer: ObservableObject {

    enum Status: Equatable {
        case idle
        case listening(UInt16)
        case connected
        case failed(String)

        var text: String {
            switch self {
            case .idle:                 return "Idle"
            case .listening(let port):  return "Listening on \(port)"
            case .connected:            return "PC connected"
            case .failed(let message):  return "Error: \(message)"
            }
        }

        var isLive: Bool { self == .connected }
    }

    @Published private(set) var status: Status = .idle
    @Published private(set) var framesPerSecond: Int = 0
    @Published var preset: ControllerPreset = .xbox {
        didSet { announcePreset() }
    }

    let device: DeviceProfile = .detect()

    /// Frame send rate. 125 Hz matches a wired Xbox pad and stays well inside
    /// what the USB tunnel handles without buffering.
    var sendRate: Int = 125 {
        didSet { if pump != nil { startPump() } }
    }

    private var listener: NWListener?
    private var connection: NWConnection?
    private var pump: DispatchSourceTimer?
    private var heartbeat: DispatchSourceTimer?
    private let queue = DispatchQueue(label: "xpad.net", qos: .userInteractive)
    private let lock = NSLock()
    private var state = PadState()
    private var sentSinceTick = 0
    private let log = Logger(subsystem: "xpad", category: "net")

    // MARK: lifecycle

    func start(port: UInt16 = Wire.defaultPort) {
        stop()
        guard let nwPort = NWEndpoint.Port(rawValue: port) else {
            status = .failed("invalid port \(port)")
            return
        }
        do {
            let params = NWParameters.tcp
            params.allowLocalEndpointReuse = true
            params.includePeerToPeer = false
            if let tcp = params.defaultProtocolStack.transportProtocol
                as? NWProtocolTCP.Options {
                tcp.noDelay = true
                tcp.connectionTimeout = 5
            }

            let newListener = try NWListener(using: params, on: nwPort)
            newListener.newConnectionHandler = { [weak self] conn in
                Task { @MainActor in self?.accept(conn) }
            }
            newListener.stateUpdateHandler = { [weak self] state in
                Task { @MainActor in
                    guard let self else { return }
                    switch state {
                    case .ready:
                        self.status = .listening(port)
                        self.log.info("listening on \(port)")
                    case .failed(let error):
                        self.status = .failed(error.localizedDescription)
                        self.log.error("listener failed: \(error.localizedDescription)")
                    case .cancelled:
                        if case .connected = self.status {} else { self.status = .idle }
                    default:
                        break
                    }
                }
            }
            newListener.start(queue: queue)
            listener = newListener
        } catch {
            status = .failed(error.localizedDescription)
        }
    }

    func stop() {
        stopPump()
        connection?.cancel()
        connection = nil
        listener?.cancel()
        listener = nil
        status = .idle
        framesPerSecond = 0
    }

    // MARK: connection

    private func accept(_ conn: NWConnection) {
        connection?.cancel()          // single client; last one wins
        connection = conn
        conn.stateUpdateHandler = { [weak self] state in
            Task { @MainActor in
                guard let self else { return }
                switch state {
                case .ready:
                    self.status = .connected
                    self.log.info("PC connected")
                    self.announcePreset()
                    self.startPump()
                case .failed(let error):
                    self.log.error("connection failed: \(error.localizedDescription)")
                    self.handleDrop()
                case .cancelled:
                    self.handleDrop()
                default:
                    break
                }
            }
        }
        conn.start(queue: queue)
    }

    private func handleDrop() {
        stopPump()
        connection = nil
        framesPerSecond = 0
        if let listener, listener.state == .ready {
            status = .listening(listener.port?.rawValue ?? Wire.defaultPort)
        } else {
            status = .idle
        }
        lock.lock(); state.reset(); lock.unlock()
    }

    // MARK: pump

    private func startPump() {
        stopPump()
        let interval = max(1, Int(1000.0 / Double(max(1, sendRate))))

        let timer = DispatchSource.makeTimerSource(queue: queue)
        timer.schedule(deadline: .now(), repeating: .milliseconds(interval),
                       leeway: .milliseconds(1))
        timer.setEventHandler { [weak self] in self?.sendFrame() }
        timer.resume()
        pump = timer

        let tick = DispatchSource.makeTimerSource(queue: .main)
        tick.schedule(deadline: .now() + 1, repeating: 1.0)
        tick.setEventHandler { [weak self] in
            guard let self else { return }
            self.framesPerSecond = self.sentSinceTick
            self.sentSinceTick = 0
        }
        tick.resume()
        heartbeat = tick
    }

    private func stopPump() {
        pump?.cancel(); pump = nil
        heartbeat?.cancel(); heartbeat = nil
    }

    private nonisolated func sendFrame() {
        Task { @MainActor in
            guard let conn = self.connection, conn.state == .ready else { return }
            self.lock.lock()
            let snapshot = self.state
            self.lock.unlock()
            conn.send(content: FrameCodec.input(snapshot), completion: .idempotent)
            self.sentSinceTick += 1
        }
    }

    private func announcePreset() {
        guard let conn = connection, conn.state == .ready else { return }
        conn.send(content: FrameCodec.hello(preset: preset, device: device),
                  completion: .idempotent)
        log.info("announced preset \(self.preset.rawValue, privacy: .public)")
    }

    // MARK: input

    /// Thread-safe mutation used by every on-screen control.
    func mutate(_ block: (inout PadState) -> Void) {
        lock.lock()
        block(&state)
        lock.unlock()
    }

    func releaseEverything() {
        lock.lock()
        state.reset()
        lock.unlock()
    }
}
