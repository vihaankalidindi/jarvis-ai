import AVFoundation
import Foundation

@MainActor
final class JarvisMicrophone {
    private let engine = AVAudioEngine()
    private var continuation: AsyncStream<Data>.Continuation?

    func start() throws -> AsyncStream<Data> {
        stop()
        #if os(iOS)
        let session = AVAudioSession.sharedInstance()
        try session.setCategory(.playAndRecord, mode: .voiceChat, options: [.defaultToSpeaker])
        try session.setActive(true)
        #elseif os(watchOS)
        let session = AVAudioSession.sharedInstance()
        try session.setCategory(.playAndRecord)
        try session.setActive(true)
        #endif
        let input = engine.inputNode
        let hardware = input.outputFormat(forBus: 0)
        guard hardware.sampleRate > 0, hardware.channelCount > 0,
              let format = AVAudioFormat(commonFormat: .pcmFormatInt16, sampleRate: 16_000, channels: 1, interleaved: true),
              let converter = AVAudioConverter(from: hardware, to: format)
        else { throw JarvisFailure("The microphone format is unavailable.") }

        let (stream, updates) = AsyncStream<Data>.makeStream(bufferingPolicy: .bufferingNewest(12))
        continuation = updates
        input.installTap(onBus: 0, bufferSize: 2_048, format: hardware) { buffer, _ in
            let capacity = AVAudioFrameCount(ceil(Double(buffer.frameLength) * 16_000 / hardware.sampleRate)) + 32
            guard let output = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: capacity) else { return }
            var provided = false
            var error: NSError?
            converter.convert(to: output, error: &error) { _, status in
                status.pointee = provided ? .noDataNow : .haveData
                defer { provided = true }
                return provided ? nil : buffer
            }
            if error == nil, let samples = output.int16ChannelData?[0], output.frameLength > 0 {
                updates.yield(Data(bytes: samples, count: Int(output.frameLength) * 2))
            }
        }
        do {
            try engine.start()
        } catch {
            stop()
            throw error
        }
        return stream
    }

    func stop() {
        guard let continuation else { return }
        engine.stop()
        engine.inputNode.removeTap(onBus: 0)
        continuation.finish()
        self.continuation = nil
    }
}

@MainActor
final class JarvisSpeaker: NSObject, AVAudioPlayerDelegate {
    private var player: AVAudioPlayer?
    private var queue: [Data] = []
    var busy: Bool { player != nil || !queue.isEmpty }

    func add(_ audio: Data) {
        queue.append(audio)
        if player == nil { next() }
    }

    private func next() {
        player = nil
        while !queue.isEmpty {
            do {
                let next = try AVAudioPlayer(data: queue.removeFirst())
                next.delegate = self
                if next.play() {
                    player = next
                    return
                }
            } catch { continue }
        }
    }

    func stop() {
        queue.removeAll()
        player?.stop()
        player = nil
    }

    nonisolated func audioPlayerDidFinishPlaying(_ player: AVAudioPlayer, successfully flag: Bool) {
        Task { @MainActor [weak self] in self?.next() }
    }
}
