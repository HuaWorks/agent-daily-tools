import Foundation

struct ModelUsage: Identifiable {
    var id: String { model }
    let model: String
    let total: Int64
    let cacheRead: Int64

    var service: Service? {
        // A routing client can call another provider's model.
        let components = model.lowercased().split(separator: "/")
        guard let name = components.last else { return nil }
        if name.hasPrefix("deepseek") { return .deepSeek }
        if name.hasPrefix("claude") { return .claude }
        if name == "grok" || name.hasPrefix("grok-") || name.hasPrefix("cursor-grok-") { return .grok }
        if name.hasPrefix("mimo") { return .mimo }
        if name.hasPrefix("gpt-") || name.hasPrefix("codex") { return .codex }
        if ["o1", "o3", "o4"].contains(name.split(separator: "-").first.map(String.init) ?? "") { return .codex }
        switch components.dropLast().last {
        case "deepseek": return .deepSeek
        case "anthropic": return .claude
        case "openai": return .codex
        default: return nil
        }
    }
}

struct DailyUsage {
    let models: [ModelUsage]
    var total: Int64 { models.reduce(0) { $0 + $1.total } }
    var cacheRead: Int64 { models.reduce(0) { $0 + $1.cacheRead } }

    func models(for service: Service?) -> [ModelUsage] {
        models.filter { $0.service == service }
    }

    func total(for service: Service) -> Int64 {
        models(for: service).reduce(0) { $0 + $1.total }
    }

    static func compactCount(_ count: Int64) -> String {
        guard count >= 1_000 else { return String(count) }
        // At two decimal places, 999.995K already rounds to 1M.
        let useMillions = count >= 999_995
        let value = Double(count) / (useMillions ? 1_000_000 : 1_000)
        let number = value.formatted(.number.locale(Locale(identifier: "en_US_POSIX"))
            .grouping(.never).precision(.fractionLength(0...2)))
        return number + (useMillions ? "M" : "K")
    }

    static func aggregate(_ usages: [ModelUsage]) -> DailyUsage {
        let groups = Dictionary(grouping: usages, by: \.model)
        var models: [ModelUsage] = groups.map { model, rows in
            ModelUsage(model: model, total: rows.reduce(0) { $0 + $1.total },
                       cacheRead: rows.reduce(0) { $0 + $1.cacheRead })
        }
        models.sort { $0.total == $1.total ? $0.model < $1.model : $0.total > $1.total }
        return DailyUsage(models: models)
    }

    static func read(at now: Date = Date(), home: URL = FileManager.default.homeDirectoryForCurrentUser,
                     environment: [String: String] = ProcessInfo.processInfo.environment) throws -> DailyUsage {
        var collector = LocalUsage(now: now, home: home, environment: environment)
        return try aggregate(collector.readEvents().values.map(\.usage))
    }
}
