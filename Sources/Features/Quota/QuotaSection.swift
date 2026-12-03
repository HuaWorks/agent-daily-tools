import SwiftUI

struct QuotaSection: View {
    @ObservedObject var board: Board

    private func summary(_ service: Service) -> String {
        let card = board.cards[service]
        if let w = card?.quota?.windows.first {
            let percent = w.remaining.formatted(.number.precision(.fractionLength(0...1)))
            return "\(w.label) \(percent)%"
        }
        if let balances = card?.quota?.balances, !balances.isEmpty {
            return balances.map(\.total).joined(separator: " / ")
        }
        if let plan = card?.quota?.plan { return plan.remaining.formatted() + " 积分" }
        if let credit = card?.quota?.credit { return credit }
        return card?.error == nil ? "查询中" : "查询失败"
    }

    private var cards: some View {
        VStack(alignment: .leading, spacing: 9) {
            ForEach(board.layout, id: \.self) { service in
                QuotaCard(board: board, service: service, state: board.cards[service] ?? CardState(),
                          models: board.usageReport?.todayUsage(for: service).models ?? [])
            }
        }
    }

    var body: some View {
        if board.layout.isEmpty {
            AddServiceMenu(board: board)
        } else if board.collapsed {
            let maxHeight = max(180, (NSScreen.screens.map { $0.visibleFrame.height }.min() ?? 800) - 141 - ToolShortcuts.height)
            ViewThatFits(in: .vertical) {
                compactCards.fixedSize(horizontal: false, vertical: true)
                ScrollView { compactCards }.frame(height: maxHeight)
            }.frame(maxHeight: maxHeight)
        } else {
            let maxHeight = max(180, (NSScreen.screens.map { $0.visibleFrame.height }.min() ?? 800) - 141 - ToolShortcuts.height)
            ViewThatFits(in: .vertical) {
                cards.fixedSize(horizontal: false, vertical: true)
                ScrollView { cards }.frame(height: maxHeight)
            }.frame(maxHeight: maxHeight)
            HStack(spacing: 5) {
                Image(systemName: "clock.arrow.circlepath")
                Text("每 5 分钟查询")
                Spacer()
                if board.cards.values.contains(where: { $0.busy }) { Text("更新中…") }
            }.font(.system(size: 10)).foregroundStyle(.secondary).padding(.horizontal, 2)
        }
    }

    private var compactCards: some View {
        LazyVGrid(columns: Array(repeating: GridItem(.flexible(), alignment: .leading), count: 2), alignment: .leading, spacing: 8) {
            ForEach(board.layout, id: \.self) { service in
                VStack(alignment: .leading, spacing: 3) {
                    HStack(spacing: 3) {
                        Text(service.title).fontWeight(.semibold).lineLimit(1).help(service.title)
                        if let credits = board.cards[service]?.quota?.resetCredits {
                            let resets = credits.count
                            Label("\(resets)", systemImage: "arrow.counterclockwise")
                                .help((["可用重置 \(resets) 次"] + credits.map(\.expiryText)).joined(separator: "\n"))
                                .accessibilityLabel("可用重置 \(resets) 次")
                        }
                        Spacer(minLength: 0)
                        CardActions(board: board, service: service)
                    }
                    Text(summary(service)).monospacedDigit().foregroundStyle(.secondary)
                    let count = board.usageReport?.todayUsage(for: service).total
                    let amount = count.map(DailyUsage.compactCount) ?? "—"
                    Text("今日 \(amount) Token")
                        .monospacedDigit()
                        .help(count.map { "今日已用 " + $0.formatted() + " Token" } ?? board.usageError ?? "读取中…")
                }.frame(maxWidth: .infinity, alignment: .leading)
            }
        }.font(.caption)
    }
}

struct AddServiceMenu: View {
    @ObservedObject var board: Board

    var body: some View {
        Menu {
            ForEach(Service.allCases.filter { !board.layout.contains($0) }, id: \.self) { service in
                Button(service.title) { board.add(service) }
            }
        } label: {
            if board.layout.isEmpty {
                Label("添加服务", systemImage: "plus")
            } else {
                Image(systemName: "plus").frame(width: 24, height: 24)
            }
        }
        .menuStyle(.borderlessButton)
        .menuIndicator(.hidden)
        .fixedSize()
        .help("添加服务")
        .accessibilityLabel("添加服务")
    }
}
