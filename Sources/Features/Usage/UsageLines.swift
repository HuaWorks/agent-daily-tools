import Foundation
import CZstd

// Parse complete lines even while another process is appending to the last zstd frame.
func readUsageLines(_ url: URL, visit: (Data) -> Void) throws {
    let file = try FileHandle(forReadingFrom: url)
    defer { try? file.close() }
    var tail = Data()
    func consume(_ bytes: Data) {
        var start = bytes.startIndex
        while let end = bytes[start...].firstIndex(of: 10) {
            if tail.isEmpty {
                visit(bytes[start..<end])
            } else {
                tail.append(bytes[start..<end])
                visit(tail)
                tail.removeAll(keepingCapacity: false)
            }
            start = end + 1
        }
        tail.append(bytes[start...])
    }
    if ["zst", "zstd"].contains(url.pathExtension) {
        guard let stream = ZSTD_createDStream() else { throw CocoaError(.fileReadUnknown) }
        defer { ZSTD_freeDStream(stream) }
        guard ZSTD_isError(ZSTD_initDStream(stream)) == 0 else { throw CocoaError(.fileReadCorruptFile) }
        var scratch = Data(count: ZSTD_DStreamOutSize())
        while let chunk = try file.read(upToCount: 65536), !chunk.isEmpty {
            try chunk.withUnsafeBytes { src in
                var input = ZSTD_inBuffer(src: src.baseAddress, size: src.count, pos: 0)
                repeat {
                    let written = try scratch.withUnsafeMutableBytes { dst in
                        var output = ZSTD_outBuffer(dst: dst.baseAddress, size: dst.count, pos: 0)
                        let result = ZSTD_decompressStream(stream, &output, &input)
                        guard ZSTD_isError(result) == 0 else { throw CocoaError(.fileReadCorruptFile) }
                        return output.pos
                    }
                    consume(scratch.prefix(written))
                } while input.pos < input.size
            }
        }
    } else {
        while let chunk = try file.read(upToCount: 65536), !chunk.isEmpty { consume(chunk) }
    }
    if !tail.isEmpty { visit(tail) }
}
