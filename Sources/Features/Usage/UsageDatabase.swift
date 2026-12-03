import CryptoKit
import Foundation
import SQLite3

struct UsageHistoryRow {
    let day: Date
    let usage: ModelUsage
}

final class UsageDatabase {
    static let location = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        .appendingPathComponent("Agent Daily Tools/usage.sqlite3")
    private let db: OpaquePointer
    private static let transient = unsafeBitCast(-1, to: sqlite3_destructor_type.self)
    private let dayFormat: DateFormatter = {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.calendar = Calendar(identifier: .gregorian)
        f.timeZone = .current
        f.dateFormat = "yyyy-MM-dd"
        return f
    }()

    init(url: URL = UsageDatabase.location) throws {
        try FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
        var handle: OpaquePointer?
        guard sqlite3_open_v2(url.path, &handle, SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE, nil) == SQLITE_OK,
              let handle else {
            sqlite3_close(handle)
            throw QueryError.message("无法打开本机用量数据库")
        }
        db = handle
        sqlite3_busy_timeout(db, 5000)
        try execute("""
            CREATE TABLE IF NOT EXISTS usage_event(
                id BLOB PRIMARY KEY, day TEXT NOT NULL, model TEXT NOT NULL,
                total INTEGER NOT NULL, cache_read INTEGER NOT NULL
            ) WITHOUT ROWID;
            CREATE INDEX IF NOT EXISTS usage_day ON usage_event(day,model);
            CREATE TABLE IF NOT EXISTS import_state(id INTEGER PRIMARY KEY CHECK(id=1), closed_before INTEGER NOT NULL)
            """)
    }

    deinit { sqlite3_close(db) }

    private var failure: QueryError { .message("本机用量数据库出错：" + String(cString: sqlite3_errmsg(db))) }

    private func execute(_ sql: String) throws {
        guard sqlite3_exec(db, sql, nil, nil, nil) == SQLITE_OK else { throw failure }
    }

    private func statement(_ sql: String) throws -> OpaquePointer {
        var stmt: OpaquePointer?
        guard sqlite3_prepare_v2(db, sql, -1, &stmt, nil) == SQLITE_OK, let stmt else { throw failure }
        return stmt
    }

    // A response can appear in multiple files or later gain a final (larger) token count.
    // Hashing its existing identity lets us merge repeat scans without storing session IDs or content.
    func save(_ events: [String: UsageEvent], closedBefore: Date? = nil) throws {
        try execute("BEGIN IMMEDIATE")
        do {
            let put = try statement("""
                INSERT INTO usage_event(id,day,model,total,cache_read) VALUES(?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET model=excluded.model,total=excluded.total,cache_read=excluded.cache_read
                WHERE excluded.total > usage_event.total
                   OR (excluded.total = usage_event.total AND excluded.cache_read > usage_event.cache_read)
                """)
            defer { sqlite3_finalize(put) }
            var days: [Date: String] = [:]
            let calendar = Calendar.current
            for (key, event) in events {
                let midnight = calendar.startOfDay(for: event.date)
                let day = days[midnight] ?? dayFormat.string(from: midnight)
                days[midnight] = day
                let digest = SHA256.hash(data: Data(key.utf8))
                let bound = digest.withUnsafeBytes { sqlite3_bind_blob(put, 1, $0.baseAddress, Int32($0.count), Self.transient) }
                guard bound == SQLITE_OK,
                      sqlite3_bind_text(put, 2, day, -1, Self.transient) == SQLITE_OK,
                      sqlite3_bind_text(put, 3, event.usage.model, -1, Self.transient) == SQLITE_OK,
                      sqlite3_bind_int64(put, 4, event.usage.total) == SQLITE_OK,
                      sqlite3_bind_int64(put, 5, event.usage.cacheRead) == SQLITE_OK,
                      sqlite3_step(put) == SQLITE_DONE else { throw failure }
                sqlite3_reset(put)
            }
            if let closedBefore {
                let mark = try statement("""
                    INSERT INTO import_state(id,closed_before) VALUES(1,?)
                    ON CONFLICT(id) DO UPDATE SET closed_before=max(closed_before,excluded.closed_before)
                    """)
                defer { sqlite3_finalize(mark) }
                sqlite3_bind_int64(mark, 1, Int64(closedBefore.timeIntervalSince1970))
                guard sqlite3_step(mark) == SQLITE_DONE else { throw failure }
            }
            try execute("COMMIT")
        } catch {
            try? execute("ROLLBACK")
            throw error
        }
    }

    func history() throws -> [UsageHistoryRow] {
        let stmt = try statement("SELECT day,model,sum(total),sum(cache_read) FROM usage_event GROUP BY day,model ORDER BY day,model")
        defer { sqlite3_finalize(stmt) }
        var rows: [UsageHistoryRow] = []
        var result = sqlite3_step(stmt)
        while result == SQLITE_ROW {
            guard let day = dayFormat.date(from: String(cString: sqlite3_column_text(stmt, 0))) else { throw failure }
            let model = ModelUsage(model: String(cString: sqlite3_column_text(stmt, 1)), total: sqlite3_column_int64(stmt, 2),
                                   cacheRead: sqlite3_column_int64(stmt, 3))
            rows.append(UsageHistoryRow(day: day, usage: model))
            result = sqlite3_step(stmt)
        }
        guard result == SQLITE_DONE else { throw failure }
        return rows
    }

    func catchUp(before today: Date, home: URL = FileManager.default.homeDirectoryForCurrentUser,
                 environment: [String: String] = ProcessInfo.processInfo.environment) throws {
        let stmt = try statement("SELECT closed_before FROM import_state WHERE id=1")
        let status = sqlite3_step(stmt)
        let last = status == SQLITE_ROW ? Date(timeIntervalSince1970: Double(sqlite3_column_int64(stmt, 0))) : nil
        sqlite3_finalize(stmt)
        guard status == SQLITE_ROW || status == SQLITE_DONE else { throw failure }
        let since = last ?? Calendar.current.date(byAdding: .day, value: -29, to: today)!
        guard since < today else { return }
        var reader = LocalUsage(now: today.addingTimeInterval(-0.000001), since: since, home: home, environment: environment)
        try save(reader.readEvents(), closedBefore: today)
    }
}
