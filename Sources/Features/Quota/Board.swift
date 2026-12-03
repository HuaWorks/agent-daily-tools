import SwiftUI
import AppKit

struct CardState {
    var quota: Quota?
    var error: String?
    var busy = false
    var retryAfter: Date?
}

@MainActor final class Board: ObservableObject {
    private let defaults: UserDefaults
    @Published private(set) var layout: [Service] {
        didSet { defaults.set(layout.map(\.rawValue), forKey: "boardVisibleServices") }
    }

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        let services: [Service]
        let saved = defaults.stringArray(forKey: "boardVisibleServices")
        if let saved {
            services = saved.compactMap(Service.init(rawValue:))
        } else if let order = defaults.stringArray(forKey: "boardServiceOrder") {
            services = order.compactMap(Service.init(rawValue:))
        } else if let data = defaults.data(forKey: "boardCardLayout"),
                  let cards = try? JSONDecoder().decode([LegacyCard].self, from: data) {
            services = cards.compactMap { card in
                if case .service(let service) = card { return service }
                return nil
            }
        } else {
            services = Service.allCases
        }
        var seen = Set<Service>()
        // Older layouts included MiMo by default. Only a new selection opts in.
        layout = services.filter { (saved != nil || $0 != .mimo) && seen.insert($0).inserted }
        if !defaults.bool(forKey: "boardIntroducedGrok") {
            if !layout.contains(.grok) { layout.append(.grok) }
            defaults.set(layout.map(\.rawValue), forKey: "boardVisibleServices")
            defaults.set(true, forKey: "boardIntroducedGrok")
        }
        if saved == nil {
            defaults.set(layout.map(\.rawValue), forKey: "boardVisibleServices")
            defaults.removeObject(forKey: "boardServiceOrder")
            defaults.removeObject(forKey: "boardCardLayout")
        }
    }

    // Previous releases allowed individual model cards in this preference.
    private enum LegacyCard: Decodable {
        case service(Service)
        case model(String)
        case otherModels
    }

    func add(_ service: Service) {
        guard !layout.contains(service) else { return }
        layout.append(service)
        refreshQuota(service)
    }

    func remove(_ service: Service) { layout.removeAll { $0 == service } }

    func move(_ service: Service, by offset: Int) {
        guard let from = layout.firstIndex(of: service), layout.indices.contains(from + offset) else { return }
        layout.swapAt(from, from + offset)
    }

    @Published var dailyUsage: DailyUsage?
    @Published var usageError: String?
    @Published var history: [UsageHistoryRow] = []
    @Published var historyError: String?
    @Published var readingUsage = false

    func refreshDailyUsage() {
        guard !readingUsage else { return }
        readingUsage = true
        Task {
            let now = Date()
            defer {
                readingUsage = false
                if !Calendar.current.isDateInToday(now) { refreshDailyUsage() }
            }
            do {
                let events = try await Task.detached(priority: .utility) {
                    var reader = LocalUsage(now: now, home: FileManager.default.homeDirectoryForCurrentUser,
                                            environment: ProcessInfo.processInfo.environment)
                    return try reader.readEvents()
                }.value
                dailyUsage = DailyUsage.aggregate(events.values.map(\.usage))
                usageError = nil
                do {
                    history = try await Task.detached(priority: .utility) {
                        let database = try UsageDatabase()
                        try database.save(events)
                        return try database.history()
                    }.value
                    dailyUsage = DailyUsage.aggregate(history.filter { Calendar.current.isDate($0.day, inSameDayAs: now) }.map(\.usage))
                    history = try await Task.detached(priority: .utility) {
                        let database = try UsageDatabase()
                        try database.catchUp(before: Calendar.current.startOfDay(for: now))
                        return try database.history()
                    }.value
                    historyError = nil
                } catch { historyError = (error as? QueryError)?.text ?? "历史用量保存或补录失败" }
            } catch {
                dailyUsage = nil
                usageError = (error as? QueryError)?.text ?? "读取失败"
                historyError = "本次用量读取失败，显示已保存的记录"
                if let saved = try? await Task.detached(priority: .utility, operation: { try UsageDatabase().history() }).value {
                    history = saved
                }
            }
        }
    }

    @Published var cards: [Service: CardState] = [:]

    @Published var collapsed = UserDefaults.standard.bool(forKey: "panelCollapsed") {
        didSet { UserDefaults.standard.set(collapsed, forKey: "panelCollapsed") }
    }

    func refresh() {
        refreshDailyUsage()
        for service in layout { refreshQuota(service) }
    }

    func refreshQuota(_ service: Service) {
        var card = cards[service] ?? CardState()
        guard !card.busy, card.retryAfter ?? .distantPast <= Date() else { return }
        card.busy = true
        cards[service] = card
        Task {
            var result = CardState()
            do { result.quota = try await query(service) }
            catch let error as QueryError {
                result.error = error.text
                if case .limited(let date) = error { result.retryAfter = date }
            } catch { result.error = "网络连接失败，请检查网络后刷新" }
            cards[service] = result
        }
    }
}
