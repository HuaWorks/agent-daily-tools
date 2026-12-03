import Cocoa
import SwiftUI
import Combine
#if canImport(Sparkle)
import Sparkle
#endif

enum DailyToolsApp {
    static let name = "Agent Daily Tools"
}

@MainActor final class AppDelegate: NSObject, NSApplicationDelegate {
    let board = Board()
    private var statisticsWindow: NSWindow?
    var panel: NSPanel!
    var host: NSHostingView<DailyToolsPanel>!
    var item: NSStatusItem!
    var resizeSubscription: AnyCancellable?
    var timer: Timer?
    var showing: NSMenuItem!
    var pin: NSMenuItem!
#if canImport(Sparkle)
    private lazy var updater = SPUStandardUpdaterController(
        startingUpdater: true, updaterDelegate: nil, userDriverDelegate: nil
    )

    @objc private func checkForUpdates() { updater.checkForUpdates(nil) }

    @objc private func toggleAutomaticUpdates(_ sender: NSMenuItem) {
        updater.updater.automaticallyChecksForUpdates.toggle()
        sender.state = updater.updater.automaticallyChecksForUpdates ? .on : .off
    }
#endif
    func applicationDidFinishLaunching(_ notification: Notification) {
        panel = NSPanel(contentRect: .zero, styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        panel.title = DailyToolsApp.name
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panel.hasShadow = true
        panel.hidesOnDeactivate = false
        panel.isMovableByWindowBackground = true
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        panel.level = UserDefaults.standard.object(forKey: "floating") as? Bool == false ? .normal : .floating
        host = NSHostingView(rootView: DailyToolsPanel(
            board: board,
            showStatistics: { [weak self] in self?.showStatistics() },
            closePanel: { [weak self] in self?.hidePanel() }
        ))
        panel.contentView = host
        resize()
        panel.setFrameAutosaveName("QuotaBoard")
        let restored = panel.setFrameUsingName("QuotaBoard")
        showOnPreferredScreen(useDefaultPosition: !restored)
        item = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
        item.button?.image = NSImage(systemSymbolName: "gauge.with.dots.needle.67percent", accessibilityDescription: DailyToolsApp.name)
        item.button?.toolTip = DailyToolsApp.name
        let menu = NSMenu()
        showing = menu.addItem(withTitle: "隐藏面板", action: #selector(toggle), keyEquivalent: "")
        pin = menu.addItem(withTitle: "浮在其他窗口上方", action: #selector(togglePin), keyEquivalent: "")
        pin.state = panel.level == .floating ? .on : .off
        menu.addItem(withTitle: "用量统计…", action: #selector(showStatistics), keyEquivalent: "")
        menu.addItem(withTitle: "立即刷新", action: #selector(refresh), keyEquivalent: "r")
#if canImport(Sparkle)
        menu.addItem(.separator())
        menu.addItem(withTitle: "检查更新…", action: #selector(checkForUpdates), keyEquivalent: "")
        let automaticUpdates = menu.addItem(withTitle: "自动检查更新", action: #selector(toggleAutomaticUpdates(_:)), keyEquivalent: "")
        automaticUpdates.state = updater.updater.automaticallyChecksForUpdates ? .on : .off
#endif
        menu.addItem(.separator())
        menu.addItem(withTitle: "退出 " + DailyToolsApp.name, action: #selector(quit), keyEquivalent: "q")
        for entry in menu.items { entry.target = self }
        item.menu = menu
        resizeSubscription = board.objectWillChange.receive(on: DispatchQueue.main).sink { [weak self] _ in self?.resize() }
        timer = Timer.scheduledTimer(timeInterval: 300, target: self, selector: #selector(refresh), userInfo: nil, repeats: true)
        NSWorkspace.shared.notificationCenter.addObserver(self, selector: #selector(refresh), name: NSWorkspace.didWakeNotification, object: nil)
        NotificationCenter.default.addObserver(self, selector: #selector(dayChanged), name: .NSCalendarDayChanged, object: nil)
        board.refresh()
    }
    @objc func showStatistics() {
        if statisticsWindow == nil {
            let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 680, height: 520),
                                  styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
            window.title = "用量统计"
            window.isReleasedWhenClosed = false
            window.contentView = NSHostingView(rootView: UsageStatisticsView(board: board))
            window.setContentSize(NSSize(width: 680, height: 520))
            window.center()
            statisticsWindow = window
        }
        statisticsWindow?.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }
    @objc func dayChanged() { board.refreshDailyUsage() }
    private func showOnPreferredScreen(useDefaultPosition: Bool = false) {
        let builtIn = NSScreen.screens.first { screen in
            guard let number = screen.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? NSNumber else {
                return false
            }
            return CGDisplayIsBuiltin(number.uint32Value) != 0
        }
        if let target = builtIn ?? NSScreen.main ?? NSScreen.screens.first {
            let area = target.visibleFrame
            let frame = panel.frame
            if useDefaultPosition || panel.screen != target || !area.intersects(frame) {
                panel.setFrameTopLeftPoint(NSPoint(x: max(area.minX, area.maxX - frame.width - 20),
                                                   y: area.maxY - 18))
            }
        }
        resize()
        panel.orderFrontRegardless()
    }

    func resize() {
        host.invalidateIntrinsicContentSize()
        let size = host.fittingSize
        var frame = panel.frame
        let top = frame.maxY
        frame.size = size
        frame.origin.y = top - size.height
        if let screen = panel.screen?.visibleFrame {
            frame.origin.x = max(screen.minX, min(frame.minX, screen.maxX - frame.width))
            frame.origin.y = max(screen.minY, min(frame.minY, screen.maxY - frame.height))
        }
        if frame != panel.frame { panel.setFrame(frame, display: true) }
    }
    @objc func refresh() { board.refresh() }
    @objc func toggle() {
        if panel.isVisible {
            hidePanel()
        } else {
            showOnPreferredScreen()
            showing.title = "隐藏面板"
        }
    }
    private func hidePanel() {
        panel.orderOut(nil)
        showing.title = "显示面板"
    }
    @objc func togglePin() {
        panel.level = panel.level == .floating ? .normal : .floating
        pin.state = panel.level == .floating ? .on : .off
        UserDefaults.standard.set(panel.level == .floating, forKey: "floating")
    }
    @objc func quit() { NSApp.terminate(nil) }
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        showOnPreferredScreen()
        showing.title = "隐藏面板"
        return false
    }
}

if CommandLine.arguments.contains("--usage-today") {
    do {
        let report = try UsageReport.read("today")
        guard report.issues.isEmpty else { throw QueryError.message("部分日志未同步：" + report.issues.joined(separator: "、")) }
        let usage = report.todayUsage(for: nil)
        print("今日 Token", usage.total, "其中缓存读取", usage.cacheRead)
        for row in usage.models { print(row.model, row.total) }
    } catch {
        print((error as? QueryError)?.text ?? "用量读取失败")
        exit(1)
    }
} else if CommandLine.arguments.contains("--check") {
    Task {
        var failures = 0
        let args = CommandLine.arguments.drop { $0 != "--check" }.dropFirst()
        let selected = args.first.flatMap(Service.init(rawValue:))
        if !args.isEmpty && selected == nil { print("无法识别服务名"); exit(1) }
        for service in selected.map({ [$0] }) ?? Service.allCases {
            do {
                let q = try await query(service)
                print(service.rawValue, q.windows.map { "\($0.label)剩余 \($0.remaining)%" }.joined(separator: "，"), q.credit ?? "", service == .codex ? "可用重置 " + (q.resetCount.map { "\($0) 次" } ?? "暂未获取") : "")
                if service == .antigravity {
                    for window in q.windows {
                        if let reset = window.reset {
                            print(window.label, "重置时间", reset.formatted(date: .numeric, time: .shortened))
                        }
                    }
                }
                if let plan = q.plan {
                    print("剩余积分", plan.remaining, "本期总积分", plan.total, "周期结束",
                          plan.end?.formatted(date: .numeric, time: .shortened) ?? "未提供")
                }
                for balance in q.balances {
                    print("可用余额", balance.total, "充值", balance.toppedUp ?? "—", "赠金", balance.granted ?? "—")
                }
                for (index, credit) in (q.resetCredits ?? []).enumerated() {
                    print("第 \(index + 1) 次", credit.expiryText)
                }
            } catch {
                failures += 1
                print(service.rawValue, (error as? QueryError)?.text ?? "网络连接失败")
            }
        }
        exit(Int32(failures))
    }
    dispatchMain()
} else {
    MainActor.assumeIsolated {
        let app = NSApplication.shared
        let delegate = AppDelegate()
        app.delegate = delegate
        app.setActivationPolicy(.accessory)
        withExtendedLifetime(delegate) { app.run() }
    }
}
