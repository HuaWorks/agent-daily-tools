import SwiftUI
import AppKit
import CoreImage

final class ToolShortcutButton: NSButton {
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }

    var showsLaunchIndicator = false {
        didSet { needsDisplay = true }
    }

    override func draw(_ dirtyRect: NSRect) {
        super.draw(dirtyRect)
        guard showsLaunchIndicator else { return }
        let bar = NSRect(x: bounds.midX - 9, y: isFlipped ? bounds.maxY - 5 : bounds.minY + 2,
                         width: 18, height: 3)
        NSColor(srgbRed: 0.49, green: 0.85, blue: 1, alpha: 1).setFill()
        NSBezierPath(roundedRect: bar, xRadius: 1.5, yRadius: 1.5).fill()
    }
}

/// Keep the shortcuts outside the quota card list so they're available in both layouts.
struct ToolShortcuts: NSViewRepresentable {
    let compact: Bool
    private var columns: Int { compact ? Tool.allCases.count : 3 }
    private static let spacing: CGFloat = 4
    static func height(compact: Bool) -> CGFloat {
        if compact { return 38 }
        let rows = (Tool.allCases.count + 2) / 3
        return CGFloat(rows) * 44 + CGFloat(rows - 1) * spacing
    }

    func makeNSView(context: Context) -> NSStackView {
        let grid = NSStackView()
        grid.orientation = .vertical
        grid.alignment = .leading
        grid.distribution = .fillEqually
        grid.spacing = Self.spacing
        var row = NSStackView()
        for (index, tool) in Tool.allCases.enumerated() {
            if index % columns == 0 {
                row = NSStackView()
                row.orientation = .horizontal
                row.distribution = .fillEqually
                row.spacing = Self.spacing
                grid.addArrangedSubview(row)
                row.widthAnchor.constraint(equalTo: grid.widthAnchor).isActive = true
            }
            let button = ToolShortcutButton(title: "",
                                            target: context.coordinator, action: #selector(Coordinator.openTool(_:)))
            button.tag = index
            let icon = Bundle.main.url(forResource: tool.iconName, withExtension: "png", subdirectory: "ToolIcons")
                .flatMap { NSImage(contentsOf: $0) }
                ?? NSImage(systemSymbolName: "app", accessibilityDescription: nil)
            button.imageScaling = .scaleProportionallyDown
            button.isBordered = false
            button.wantsLayer = true
            button.layer?.cornerRadius = 7
            button.layer?.borderColor = NSColor(white: 0.49, alpha: 1).cgColor
            button.appearance = NSAppearance(named: .darkAqua)
            context.coordinator.register(button, icon: icon, for: tool)
            row.addArrangedSubview(button)
            button.heightAnchor.constraint(equalTo: row.heightAnchor).isActive = true
        }
        let remaining = Tool.allCases.count % columns
        if remaining > 0 {
            for _ in remaining..<columns { row.addArrangedSubview(NSView()) }
        }
        context.coordinator.start()
        return grid
    }

    func updateNSView(_ grid: NSStackView, context: Context) {}
    func makeCoordinator() -> Coordinator { Coordinator(compact: compact) }

    static func dismantleNSView(_ grid: NSStackView, coordinator: Coordinator) { coordinator.stop() }

    @MainActor final class Coordinator: NSObject {
        private let compact: Bool
        init(compact: Bool) { self.compact = compact }

        private let activity = LocalSessionActivity()
        private let imageContext = CIContext()
        private var buttons: [Tool: ToolShortcutButton] = [:]
        private var activeIcons: [Tool: NSImage] = [:]
        private var inactiveIcons: [Tool: NSImage] = [:]
        private var displayed: [Tool: ToolActivity] = [:]
        private var monitor: Task<Void, Never>?

        func register(_ button: ToolShortcutButton, icon: NSImage?, for tool: Tool) {
            buttons[tool] = button
            activeIcons[tool] = icon
            inactiveIcons[tool] = icon.map { makeInactiveIcon($0) }
            let launched = NSRunningApplication.runningApplications(withBundleIdentifier: tool.bundleID)
                .contains { !$0.isTerminated }
            render(launched ? .running : .closed, for: tool)
        }

        func start() {
            let reader = activity
            monitor = Task { [weak self] in
                while !Task.isCancelled {
                    var launched: [Tool: Date] = [:]
                    for tool in Tool.allCases {
                        if let app = NSRunningApplication.runningApplications(withBundleIdentifier: tool.bundleID)
                            .first(where: { !$0.isTerminated }) {
                            launched[tool] = app.launchDate ?? .distantPast
                        }
                    }
                    let states = await reader.snapshot(launched: launched)
                    guard !Task.isCancelled, let self else { return }
                    for (tool, state) in states where displayed[tool] != state {
                        render(state, for: tool)
                    }
                    try? await Task.sleep(nanoseconds: 3_000_000_000)
                }
            }
        }

        func stop() { monitor?.cancel(); monitor = nil }

        private func makeInactiveIcon(_ icon: NSImage) -> NSImage {
            let grayscale = icon.cgImage(forProposedRect: nil, context: nil, hints: nil).flatMap { image in
                let input = CIImage(cgImage: image)
                let output = input.applyingFilter("CIColorControls", parameters: [kCIInputSaturationKey: 0])
                return imageContext.createCGImage(output, from: input.extent)
            }.map { NSImage(cgImage: $0, size: icon.size) } ?? icon

            return NSImage(size: icon.size, flipped: false) { rect in
                grayscale.draw(in: rect, from: .zero, operation: .sourceOver, fraction: 0.6)
                return true
            }
        }

        private func render(_ state: ToolActivity, for tool: Tool) {
            guard let button = buttons[tool] else { return }
            displayed[tool] = state
            let launched = state != .closed
            button.showsLaunchIndicator = launched
            button.layer?.borderWidth = launched ? 0 : 1
            button.layer?.backgroundColor = launched
                ? NSColor(srgbRed: 0.14, green: 0.31, blue: 0.42, alpha: 1).cgColor
                : NSColor.clear.cgColor
            let icon = launched ? activeIcons[tool] : inactiveIcons[tool]
            button.image = icon?.copy() as? NSImage
            if state == .processing || state == .waiting {
                let color: NSColor = state == .waiting ? .systemYellow : .systemOrange
                let side: CGFloat = compact ? 16 : 20
                button.image?.size = NSSize(width: side, height: side)
                button.attributedTitle = NSAttributedString(string: state.title, attributes: [
                    .font: NSFont.systemFont(ofSize: 10, weight: .medium), .foregroundColor: color
                ])
                button.imagePosition = .imageAbove
            } else {
                let side: CGFloat = compact ? 22 : 30
                button.image?.size = NSSize(width: side, height: side)
                button.title = ""
                button.imagePosition = .imageOnly
            }
            button.toolTip = "打开或切换到 " + tool.rawValue + "（" + state.title + "）"
            button.setAccessibilityLabel(button.toolTip)
        }

        @objc func openTool(_ sender: NSButton) {
            let tool = Tool.allCases[sender.tag]
            Task {
                do { try await tool.bringForward() }
                catch {
                    let alert = NSAlert()
                    alert.messageText = "无法打开 " + tool.rawValue
                    alert.informativeText = error.localizedDescription
                    alert.runModal()
                }
            }
        }
    }
}
