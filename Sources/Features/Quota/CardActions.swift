import SwiftUI

extension Service {
    var title: String {
        switch self {
        case .mimo: return "MiMo Token Plan"
        case .zhipu: return "智谱 GLM Coding Plan"
        default: return rawValue
        }
    }

    var symbol: String {
        switch self {
        case .codex: return "terminal"
        case .claude: return "sun.max.fill"
        case .deepSeek: return "water.waves"
        case .antigravity: return "sparkle"
        case .zhipu: return "gauge.with.dots.needle.67percent"
        case .grok: return "sparkles"
        case .mimo: return "square.grid.2x2"
        }
    }
}

struct CardActions: View {
    @ObservedObject var board: Board
    let service: Service

    var body: some View {
        Menu {
            Button("前移一位") { board.move(service, by: -1) }
                .disabled(board.layout.first == service)
            Button("后移一位") { board.move(service, by: 1) }
                .disabled(board.layout.last == service)
            Divider()
            if service == .antigravity || service == .zhipu {
                Button("立即查询额度") { board.refreshQuota(service) }
                    .disabled(board.cards[service]?.busy == true)
            }
            if service.supportsProviderKey {
                Button("设置 API Key…") { configureKey() }
                    .disabled(board.cards[service]?.busy == true)
            }
            Button("从看板移除") { board.remove(service) }
        } label: {
            Image(systemName: "ellipsis.circle").frame(width: 22, height: 22)
        }
        .menuStyle(.borderlessButton)
        .menuIndicator(.hidden)
        .fixedSize()
        .help(service.title + "卡片操作")
        .accessibilityLabel(service.title + "卡片操作")
    }

    @MainActor private func configureKey() {
        let alert = NSAlert()
        alert.messageText = service.title + " API Key"
        alert.informativeText = "输入官方密钥，保存到本机钥匙串。"
        let field = NSSecureTextField(frame: NSRect(x: 0, y: 0, width: 280, height: 24))
        alert.accessoryView = field
        alert.addButton(withTitle: "保存")
        alert.addButton(withTitle: "取消")
        alert.window.initialFirstResponder = field
        guard alert.runModal() == .alertFirstButtonReturn else { return }
        do {
            try saveProviderKey(field.stringValue.trimmingCharacters(in: .whitespacesAndNewlines), for: service)
            board.refreshQuota(service)
        } catch {
            let notice = NSAlert()
            notice.messageText = (error as? QueryError)?.text ?? "无法保存密钥"
            notice.runModal()
        }
    }
}
