import SwiftUI

struct DailyToolsPanel: View {
    @ObservedObject var board: Board
    let showStatistics: () -> Void
    let closePanel: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 9) {
            HStack(spacing: 5) {
                HStack(spacing: 8) {
                    Image(systemName: "line.3.horizontal").font(.caption).foregroundStyle(.secondary)
                    Text(DailyToolsApp.name).font(.system(size: 16, weight: .semibold))
                    Spacer(minLength: 0)
                }
                .frame(height: 24)
                .overlay(DragArea())
                if !board.layout.isEmpty && board.layout.count < Service.allCases.count {
                    AddServiceMenu(board: board)
                }
                Button(action: showStatistics) {
                    Image(systemName: "chart.bar").frame(width: 24, height: 24).contentShape(Rectangle())
                }.buttonStyle(.plain).help("用量统计").accessibilityLabel("用量统计")
                Button(action: board.refresh) {
                    Image(systemName: "arrow.clockwise").frame(width: 24, height: 24).contentShape(Rectangle())
                }.buttonStyle(.plain).help("立即查询").accessibilityLabel("立即查询额度")
                .disabled(board.layout.allSatisfy { board.cards[$0]?.busy == true })
                Button { board.collapsed.toggle() } label: {
                    Image(systemName: board.collapsed ? "chevron.down" : "chevron.up")
                        .frame(width: 24, height: 24).contentShape(Rectangle())
                }.buttonStyle(.plain)
                .help(board.collapsed ? "展开面板" : "折叠面板")
                .accessibilityLabel(board.collapsed ? "展开面板" : "折叠面板")
                Button(action: closePanel) {
                    Image(systemName: "xmark")
                        .frame(width: 24, height: 24)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .help("关闭面板，可从菜单栏重新打开")
                .accessibilityLabel("关闭面板")
            }
            ToolShortcuts().frame(height: ToolShortcuts.height)
            QuotaSection(board: board)
        }
        .padding(14).frame(width: 310).fixedSize(horizontal: false, vertical: true)
        .background(Color(red: 0.095, green: 0.11, blue: 0.125))
        .clipShape(RoundedRectangle(cornerRadius: 16))
        .overlay(RoundedRectangle(cornerRadius: 16).strokeBorder(.white.opacity(0.13)).allowsHitTesting(false))
        .environment(\.colorScheme, .dark)
    }
}

private struct DragArea: NSViewRepresentable {
    final class Handle: NSView {
        override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
        override func resetCursorRects() {
            super.resetCursorRects()
            addCursorRect(bounds, cursor: .openHand)
        }
        override func mouseDown(with event: NSEvent) {
            window?.performDrag(with: event)
        }
    }
    func makeNSView(context: Context) -> Handle {
        let handle = Handle()
        handle.toolTip = "拖动以移动面板"
        return handle
    }
    func updateNSView(_ nsView: Handle, context: Context) {}
}
