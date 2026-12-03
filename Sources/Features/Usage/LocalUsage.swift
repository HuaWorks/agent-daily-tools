import Foundation
import SQLite3

struct UsageEvent {
    let date: Date
    let usage: ModelUsage
}

struct LocalUsage {
    let now: Date
    let home: URL
    let environment: [String: String]
    private let start: Date
    private let iso = ISO8601DateFormatter()
    private let fractional = ISO8601DateFormatter()
    private var records: [String: UsageEvent] = [:]

    init(now: Date, since: Date? = nil, home: URL, environment: [String: String]) {
        self.now = now
        self.home = home
        self.environment = environment
        start = since ?? Calendar.current.startOfDay(for: now)
        fractional.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
    }

    private func directory(_ variable: String, _ relative: String) -> URL {
        if let path = environment[variable], !path.isEmpty { return URL(fileURLWithPath: path) }
        return home.appendingPathComponent(relative)
    }

    private func date(_ raw: Any?) -> Date? {
        if let s = raw as? String { return fractional.date(from: s) ?? iso.date(from: s) }
        if let n = raw as? Double { return Date(timeIntervalSince1970: n > 100_000_000_000 ? n / 1000 : n) }
        return nil
    }

    private func includedDate(_ raw: Any?) -> Date? {
        guard let time = date(raw), start <= time && time <= now else { return nil }
        return time
    }

    private func files(_ root: URL, matching: (String) -> Bool) throws -> [URL] {
        let fm = FileManager.default
        guard fm.fileExists(atPath: root.path) else { return [] }
        let keys: [URLResourceKey] = [.isRegularFileKey, .contentModificationDateKey]
        var failure: Error?
        let enumerator = fm.enumerator(at: root, includingPropertiesForKeys: keys, options: [.skipsHiddenFiles]) { _, error in
            failure = error
            return true
        }
        var candidates: [URL] = []
        while let url = enumerator?.nextObject() as? URL {
            guard matching(url.lastPathComponent) else { continue }
            let info = try url.resourceValues(forKeys: Set(keys))
            if info.isRegularFile == true, (info.contentModificationDate ?? .distantPast) >= start {
                candidates.append(url)
            }
        }
        if let failure { throw failure }
        return candidates
    }

    private mutating func record(_ id: String, at date: Date, model: String?, total: Int64, cache: Int64 = 0) {
        guard let model, !model.isEmpty, total > 0, cache >= 0, cache <= total else { return }
        // Replayed / streamed messages may carry an earlier, partial count for the same response.
        if let old = records[id]?.usage, old.total > total || (old.total == total && old.cacheRead >= cache) { return }
        records[id] = UsageEvent(date: date, usage: ModelUsage(model: model, total: total, cacheRead: cache))
    }

    mutating func readEvents() throws -> [String: UsageEvent] {
        let codex = directory("CODEX_HOME", ".codex")
        for subdir in ["sessions", "archived_sessions"] {
            for file in try files(codex.appendingPathComponent(subdir), matching: {
                $0.hasPrefix("rollout-") && ($0.hasSuffix(".jsonl") || $0.hasSuffix(".jsonl.zst"))
            }) { try readCodex(file) }
        }
        for file in try files(directory("CLAUDE_CONFIG_DIR", ".claude").appendingPathComponent("projects"),
                              matching: { $0.hasSuffix(".jsonl") }) { try readClaude(file) }
        for file in try files(home.appendingPathComponent(".dsh/sessions"), matching: {
            $0.hasPrefix("session.") && ($0.hasSuffix(".jsonl") || $0.hasSuffix(".jsonl.zstd"))
        }) { try readHarness(file) }
        for file in try files(directory("GROK_HOME", ".grok").appendingPathComponent("sessions"),
                              matching: { $0 == "usage.json" }) { try readGrok(file) }
        let dataHome = directory("XDG_DATA_HOME", ".local/share")
        for client in ["mimocode", "opencode"] {
            try readMessages(dataHome.appendingPathComponent("\(client)/\(client).db"))
        }
        return records
    }

    private mutating func readCodex(_ file: URL) throws {
        var model: String?
        var session = file.lastPathComponent.components(separatedBy: ".jsonl")[0]
        var explicit = Set<Int64>()
        var legacy: [Int64: (String, String?, Int64, Int64)] = [:]
        let types = ["session_meta", "turn_context", "token_usage_record", "token_count"].map { Data("\"\($0)\"".utf8) }
        try readUsageLines(file) { line in
            guard types.contains(where: { line.range(of: $0) != nil }),
                  let obj = try? JSONSerialization.jsonObject(with: line) as? Object,
                  let p = obj["payload"] as? Object else { return }
            switch obj["type"] as? String {
            case "session_meta":
                session = p["id"] as? String ?? session
                model = p["model"] as? String ?? model
            case "turn_context": model = p["model"] as? String ?? model
            case "token_usage_record":
                guard let stamp = includedDate(obj["timestamp"]), let u = p["usage"] as? Object,
                      let total = u["total_tokens"] as? Int64 else { return }
                let cumulative = (p["thread_token_usage"] as? Object)?["total_tokens"] as? Int64
                if let cumulative { explicit.insert(cumulative) }
                let id = p["response_id"] as? String ?? "\(session)/\(cumulative ?? total)/\(obj["timestamp"] ?? "")"
                record("codex/" + id, at: stamp, model: p["model"] as? String ?? model ?? "Codex", total: total,
                       cache: u["cached_input_tokens"] as? Int64 ?? 0)
            case "event_msg":
                guard p["type"] as? String == "token_count", let info = p["info"] as? Object,
                      let sum = (info["total_token_usage"] as? Object)?["total_tokens"] as? Int64,
                      let u = info["last_token_usage"] as? Object, let total = u["total_tokens"] as? Int64,
                      legacy[sum] == nil else { return }
                // Keep the first timestamp for repeated rate-limit notifications, including yesterday's.
                let stamp = obj["timestamp"] as? String ?? ""
                legacy[sum] = (stamp, model, total, u["cached_input_tokens"] as? Int64 ?? 0)
            default: break
            }
        }
        for (sum, row) in legacy where !explicit.contains(sum) {
            guard let stamp = includedDate(row.0) else { continue }
            record("legacy/\(row.0)/\(sum)/\(row.2)", at: stamp, model: row.1 ?? "Codex", total: row.2, cache: row.3)
        }
    }

    private mutating func readClaude(_ file: URL) throws {
        let marker = Data("\"usage\"".utf8)
        try readUsageLines(file) { line in
            guard line.range(of: marker) != nil, let x = try? JSONSerialization.jsonObject(with: line) as? Object,
                  x["type"] as? String == "assistant", let stamp = includedDate(x["timestamp"]),
                  let message = x["message"] as? Object, let u = message["usage"] as? Object,
                  let id = message["id"] as? String ?? x["requestId"] as? String else { return }
            let cache = u["cache_read_input_tokens"] as? Int64 ?? 0
            let total = ["input_tokens", "output_tokens", "cache_creation_input_tokens"].reduce(cache) { $0 + (u[$1] as? Int64 ?? 0) }
            record("claude/" + id, at: stamp, model: message["model"] as? String, total: total, cache: cache)
        }
    }

    private mutating func readHarness(_ file: URL) throws {
        var model: String?
        let context = Data("\"request/context\"".utf8), assistant = Data("\"assistant/message\"".utf8)
        try readUsageLines(file) { line in
            guard line.range(of: context) != nil || line.range(of: assistant) != nil,
                  let x = try? JSONSerialization.jsonObject(with: line) as? Object, let data = x["data"] as? Object else { return }
            if x["type"] as? String == "request/context" { model = data["model"] as? String; return }
            guard let stamp = includedDate(x["time"]), let u = data["usage"] as? Object, let total = u["totalTokens"] as? Int64 else { return }
            let message = data["message"] as? Object
            let fallback = "\(file.deletingLastPathComponent().lastPathComponent)/\(x["seq"] ?? "")"
            record("dsh/" + (message?["id"] as? String ?? fallback), at: stamp, model: model, total: total,
                   cache: u["cacheReadTokens"] as? Int64 ?? 0)
        }
    }

    private mutating func readGrok(_ file: URL) throws {
        guard let root = try JSONSerialization.jsonObject(with: Data(contentsOf: file)) as? Object,
              let turns = root["turns"] as? [Object] else { return }
        let session = root["sessionId"] as? String ?? file.deletingLastPathComponent().lastPathComponent
        for (index, turn) in turns.enumerated() {
            guard let stamp = includedDate(turn["endedAt"]) else { continue }
            guard let total = turn["totalTokens"] as? Int64 else { continue }
            let id = "grok/\(session)/\(turn["turn"] ?? index)"
            let byModel = turn["modelUsage"] as? Object ?? [:]
            let counts = byModel.compactMapValues { ($0 as? Object)?["totalTokens"] as? Int64 }
            if !counts.isEmpty, counts.count == byModel.count, counts.values.allSatisfy({ $0 >= 0 }),
               counts.values.reduce(0, +) == total {
                for (name, count) in counts { record(id + "/" + name, at: stamp, model: name, total: count) }
            } else {
                // Keep a mixed-model turn under Grok when the file only contains a turn total.
                let model = byModel.count > 1 ? "Grok" : byModel.keys.first ?? turn["primaryModelId"] as? String ?? "Grok"
                record(id, at: stamp, model: model, total: total, cache: turn["cachedInputTokens"] as? Int64 ?? 0)
            }
        }
    }

    private mutating func readMessages(_ file: URL) throws {
        guard FileManager.default.fileExists(atPath: file.path) else { return }
        var db: OpaquePointer?
        defer { sqlite3_close(db) }
        let error = QueryError.message("无法读取 " + file.lastPathComponent + " 的用量")
        guard sqlite3_open_v2(file.path, &db, SQLITE_OPEN_READONLY, nil) == SQLITE_OK else { throw error }
        sqlite3_busy_timeout(db, 1000)
        let sql = """
            SELECT id, json_extract(data,'$.modelID'), json_extract(data,'$.tokens'), time_created
            FROM message WHERE time_created BETWEEN ? AND ? AND json_valid(data)
               AND json_extract(data,'$.role') = 'assistant'
            """
        var stmt: OpaquePointer?
        defer { sqlite3_finalize(stmt) }
        guard sqlite3_prepare_v2(db, sql, -1, &stmt, nil) == SQLITE_OK else { throw error }
        sqlite3_bind_int64(stmt, 1, Int64(start.timeIntervalSince1970 * 1000))
        sqlite3_bind_int64(stmt, 2, Int64(now.timeIntervalSince1970 * 1000))
        var code = sqlite3_step(stmt)
        while code == SQLITE_ROW {
            if let id = sqlite3_column_text(stmt, 0), let model = sqlite3_column_text(stmt, 1),
               let raw = sqlite3_column_text(stmt, 2), let u = try? JSONSerialization.jsonObject(with: Data(String(cString: raw).utf8)) as? Object {
                let cache = u["cache"] as? Object ?? [:]
                let read = cache["read"] as? Int64 ?? 0
                let components = ["input", "output", "reasoning"].reduce(read) { $0 + (u[$1] as? Int64 ?? 0) }
                let total = u["total"] as? Int64 ?? components + (cache["write"] as? Int64 ?? 0)
                let stamp = Date(timeIntervalSince1970: Double(sqlite3_column_int64(stmt, 3)) / 1000)
                record("message/" + String(cString: id), at: stamp, model: String(cString: model), total: total, cache: read)
            }
            code = sqlite3_step(stmt)
        }
        guard code == SQLITE_DONE else { throw error }
    }
}
