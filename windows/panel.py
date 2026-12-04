import json
import os
import threading
from datetime import date
from pathlib import Path

import wx
import wx.adv

import launcher
import quota
import updater
from usage import SERVICES, compact, read_report

DEFAULT_QUOTA_SERVICES = (*SERVICES[:-1], "Antigravity")
QUOTA_SERVICES = (*DEFAULT_QUOTA_SERVICES, "智谱 GLM Coding Plan", "MiMo")

TITLE = "Agent Daily Tools"
# Stable WM_COMMAND ID shared by the running frame and a second launch.
RESTORE_PANEL_COMMAND = 16001
DATA = Path(os.environ["LOCALAPPDATA"]) / TITLE
DB = DATA / "usage.sqlite3"
PREFS = DATA / "panel.json"
TOOL_ICONS = Path(__file__).resolve().with_name("tool-icons")
if not TOOL_ICONS.is_dir():
    TOOL_ICONS = Path(__file__).resolve().parents[1] / "shared/tool-icons/light"

TOOL_ICON_NAMES = {
    "Claude Code": "claude", "Codex": "codex", "DeepSeek Harness": "deepseek",
    "Cursor": "cursor", "Antigravity": "antigravity", "ZCode": "zcode",
}


def button(parent, label, action):
    control = wx.Button(parent, label=label, style=wx.BU_EXACTFIT)
    control.Bind(wx.EVT_BUTTON, lambda _: action())
    return control


class Statistics(wx.Frame):
    def __init__(self, parent):
        super().__init__(parent, title="用量统计", size=(760, 560))
        self.report = {}
        self.SetMinSize((560, 400))
        panel = wx.Panel(self)
        layout = wx.BoxSizer(wx.VERTICAL)
        filters = wx.BoxSizer(wx.HORIZONTAL)
        self.period = wx.Choice(panel, choices=["近 7 天", "近 30 天", "全部历史"])
        self.kind = wx.Choice(panel, choices=["全部服务", *SERVICES, "其他"])
        for control in (self.period, self.kind):
            control.SetSelection(0)
            filters.Add(control, 0, wx.RIGHT, 8)
            control.Bind(wx.EVT_CHOICE, lambda _: self.render())
        self.total = wx.StaticText(panel)
        filters.AddStretchSpacer()
        filters.Add(self.total, 0, wx.ALIGN_CENTER_VERTICAL)
        layout.Add(filters, 0, wx.EXPAND | wx.ALL, 12)
        self.days = wx.ListCtrl(panel, style=wx.LC_REPORT | wx.LC_SINGLE_SEL)
        for i, (label, width) in enumerate((("日期", 130), ("每日用量", 180), ("Token", 130), ("缓存读取", 130))):
            self.days.InsertColumn(i, label, width=width)
        self.days.Bind(wx.EVT_LIST_ITEM_SELECTED, lambda e: self.details(self.days.GetItemText(e.GetIndex())))
        layout.Add(self.days, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 12)
        line = wx.BoxSizer(wx.HORIZONTAL)
        self.heading = wx.StaticText(panel, label="模型用量")
        line.Add(self.heading, 0, wx.ALIGN_CENTER_VERTICAL)
        line.AddStretchSpacer()
        line.Add(button(panel, "整个时段", self.render))
        layout.Add(line, 0, wx.EXPAND | wx.ALL, 12)
        self.models = wx.ListCtrl(panel, style=wx.LC_REPORT)
        for i, (label, width) in enumerate((("模型", 275), ("Token", 140), ("缓存读取", 140))):
            self.models.InsertColumn(i, label, width=width)
        layout.Add(self.models, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 12)
        panel.SetSizer(layout)

    @staticmethod
    def insert(view, cells):
        i = view.InsertItem(view.GetItemCount(), cells[0])
        for col, text in enumerate(cells[1:], 1):
            view.SetItem(i, col, text)

    def render(self):
        period = ("week", "month", "all")[self.period.GetSelection()]
        interval = self.report.get("periods", {}).get(period, {})
        kind = self.kind.GetStringSelection() if self.kind.GetSelection() else "all"
        self.summary = interval.get("summary", {}).get(kind, {})
        self.daily = {day: groups[kind] for day, groups in self.report.get("days", {}).items()
                      if day >= interval.get("start", "") and kind in groups}
        maximum = max((v["total"] for v in self.daily.values()), default=1)
        self.days.DeleteAllItems()
        for day, bucket in sorted(self.daily.items(), reverse=True):
            total, cache = bucket["total"], bucket["cacheRead"]
            self.insert(self.days, (day, "▰" * max(1, round(14 * total / maximum)), f"{total:,}", f"{cache:,}"))
        self.total.SetLabel("合计 " + compact(self.summary.get("total", 0)) + " Token")
        self.details(None)
        self.Layout()

    def details(self, selected):
        self.heading.SetLabel((selected or "整个时段") + " · 模型用量")
        bucket = self.daily.get(selected, {}) if selected else self.summary
        self.models.DeleteAllItems()
        for row in bucket.get("models", []):
            self.insert(self.models, (row["model"], f"{row['total']:,}", f"{row['cacheRead']:,}"))


class Tray(wx.adv.TaskBarIcon):
    def __init__(self, frame):
        super().__init__()
        self.frame = frame
        self.SetIcon(frame.GetIcon(), TITLE)
        self.Bind(wx.adv.EVT_TASKBAR_LEFT_UP, lambda _: frame.restore())

    def CreatePopupMenu(self):
        menu = wx.Menu()
        for label, fn in (("显示面板", self.frame.restore), ("用量统计", self.frame.statistics), ("检查更新…", self.frame.check_update)):
            item = menu.Append(wx.ID_ANY, label)
            menu.Bind(wx.EVT_MENU, lambda _, action=fn: action(), item)
        if self.frame.updater:
            automatic = menu.AppendCheckItem(wx.ID_ANY, "自动检查更新")
            automatic.Check(self.frame.prefs.get("automaticUpdates", True))
            menu.Bind(wx.EVT_MENU, lambda event: self.frame.set_automatic(event.IsChecked()), automatic)
        menu.AppendSeparator()
        quit_item = menu.Append(wx.ID_ANY, "退出")
        menu.Bind(wx.EVT_MENU, lambda _: self.frame.quit(), quit_item)
        return menu


def visible_panel_position(frame, areas, primary):
    """Keep usable placements, including windows spanning adjacent displays."""
    uncovered = wx.Region(frame)
    target = primary
    largest = 0
    for area in areas:
        uncovered.Subtract(area)
        if uncovered.IsEmpty():
            return frame.GetPosition()
        overlap = wx.Rect(frame).Intersect(area)
        size = overlap.width * overlap.height
        if size > largest:
            largest, target = size, area

    x = max(target.x, min(frame.x, target.x + target.width - frame.width))
    y = max(target.y, min(frame.y, target.y + target.height - frame.height))
    return wx.Point(x, y)


class Board(wx.Frame):
    def __init__(self, offline=False):
        super().__init__(None, title=TITLE, style=wx.DEFAULT_FRAME_STYLE & ~wx.MAXIMIZE_BOX)
        self.prefs = quota.read_json(PREFS)
        self.order = list(dict.fromkeys(s for s in self.prefs.get("services", DEFAULT_QUOTA_SERVICES) if s in QUOTA_SERVICES))
        self.paths = self.prefs.get("paths", {})
        self.small = self.prefs.get("collapsed", False)
        self.expanded_style = self.GetWindowStyleFlag() | wx.STAY_ON_TOP
        self.drag_offset = None
        self.report, self.quotas, self.jobs = {}, {}, set()
        self.stats = None
        self.closing = False
        self.apps = {}
        self.tools = {}
        self.offline = offline
        self.SetIcon(wx.ArtProvider.GetIcon(wx.ART_REPORT_VIEW, wx.ART_FRAME_ICON, (32, 32)))
        panel = self.panel = wx.Panel(self)
        layout = wx.BoxSizer(wx.VERTICAL)
        toolbar = wx.BoxSizer(wx.HORIZONTAL)
        self.grip = wx.StaticText(panel, label="≡")
        self.grip.SetToolTip("拖动以移动面板")
        self.grip.SetCursor(wx.Cursor(wx.CURSOR_SIZING))
        self.grip.Bind(wx.EVT_LEFT_DOWN, self.begin_drag)
        self.grip.Bind(wx.EVT_MOTION, self.drag)
        self.grip.Bind(wx.EVT_LEFT_UP, self.end_drag)
        self.grip.Bind(wx.EVT_MOUSE_CAPTURE_LOST, self.end_drag)
        toolbar.Add(self.grip, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, self.FromDIP(4))
        self.tool_grid = wx.GridSizer(cols=3, vgap=4, hgap=4)
        for name in launcher.TOOLS:
            control = button(panel, {"Claude Code":"Cl", "Codex":"Cx", "DeepSeek Harness":"DS", "Cursor":"Cu", "Antigravity":"Ag", "ZCode":"Zc"}[name],
                             lambda n=name: self.activate(n))
            control.SetMinSize(self.FromDIP((38, 33)))
            icon = TOOL_ICONS / (TOOL_ICON_NAMES[name] + ".png")
            if icon.is_file():
                image = wx.Image(str(icon), wx.BITMAP_TYPE_PNG)
                if image.IsOk():
                    size = self.FromDIP(24)
                    control.SetBitmap(wx.Bitmap(image.Scale(size, size, wx.IMAGE_QUALITY_HIGH)))
                    control.SetLabel("")
            control.SetToolTip(name + " · 点击切换，右键选择程序")
            control.Bind(wx.EVT_CONTEXT_MENU, lambda _, n=name: self.choose(n))
            self.tools[name] = control
            self.tool_grid.Add(control, 0, wx.EXPAND)
        toolbar.Add(self.tool_grid, 1, wx.EXPAND)
        self.expand = button(panel, "⌄", self.toggle)
        self.expand.SetToolTip("展开面板")
        self.expand.SetName("展开面板")
        toolbar.Add(self.expand, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, self.FromDIP(4))
        layout.Add(toolbar, 0, wx.EXPAND | wx.ALL, self.FromDIP(5))
        self.card_area = wx.ScrolledWindow(panel, style=wx.VSCROLL)
        self.card_area.SetScrollRate(0, self.FromDIP(12))
        self.cards = wx.BoxSizer(wx.VERTICAL)
        self.card_area.SetSizer(self.cards)
        layout.Add(self.card_area, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)
        actions = wx.BoxSizer(wx.HORIZONTAL)
        self.status = wx.StaticText(panel, label="")
        actions.Add(self.status, 1, wx.ALIGN_CENTER_VERTICAL)
        for label, fn in (("统计", self.statistics), ("＋", self.add), ("刷新", self.refresh)):
            actions.Add(button(panel, label, fn), 0, wx.RIGHT, 4)
        actions.Add(button(panel, "折叠", self.toggle))
        self.action_row = layout.Add(actions, 0, wx.EXPAND | wx.ALL, 10)
        panel.SetSizer(layout)
        self.updater = None
        self.update_error = ""
        self.tray = Tray(self)
        self.Bind(wx.EVT_CLOSE, self.on_close)
        self.Bind(wx.EVT_MENU, lambda _: self.restore(), id=RESTORE_PANEL_COMMAND)
        self.Bind(wx.EVT_DISPLAY_CHANGED, self.on_display_change)
        self.Bind(wx.EVT_ICONIZE, self.on_iconize)
        self.refresh_timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, lambda _: self.refresh(), self.refresh_timer)
        self.refresh_timer.Start(300_000)
        self.tools_timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, lambda _: self.tool_state(), self.tools_timer)
        self.tools_timer.Start(3500)
        self.set_layout_mode()
        area = wx.Display(0).GetClientArea()
        x, y = self.prefs.get("position", [area.GetRight() - self.GetSize().width - 16, area.y + 20])
        self.SetPosition((int(x), int(y)))
        self.ensure_visible_position()
        if not offline:
            try:
                self.report = read_report("history", DB)
                self.render()
            except (OSError, ValueError):
                self.status.SetLabel("暂时无法读取用量历史")
            self.job("applications", launcher.start_apps, self.discovered)
            self.refresh()

    def discovered(self, result):
        self.apps = result
        self.tool_state()

    def ensure_visible_position(self):
        if self.closing or self.IsIconized():
            return
        areas = []
        primary = None
        for index in range(wx.Display.GetCount()):
            display = wx.Display(index)
            area = display.GetClientArea()
            if area.width > 0 and area.height > 0:
                areas.append(area)
                if display.IsPrimary():
                    primary = area
        if not areas:
            return
        frame = self.GetRect()
        position = visible_panel_position(frame, areas, primary if primary is not None else areas[0])
        if position != frame.GetPosition():
            self.SetPosition(position)

    def on_display_change(self, event):
        event.Skip()
        # Wait until wx has refreshed its monitor list and Windows has applied the new geometry.
        wx.CallAfter(self.refit_on_screen)

    def refit_on_screen(self):
        if not self.closing and not self.IsIconized() and wx.Display.GetCount():
            self.render()
            self.ensure_visible_position()

    def on_iconize(self, event):
        event.Skip()
        if not event.IsIconized():
            wx.CallAfter(self.refit_on_screen)

    def restore(self):
        if self.IsIconized():
            self.Iconize(False)
        self.ensure_visible_position()
        self.Show()
        self.Raise()

    def save(self):
        DATA.mkdir(parents=True, exist_ok=True)
        self.prefs.update(services=self.order, paths=self.paths, collapsed=self.small, position=list(self.GetPosition()))
        tmp = PREFS.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.prefs, ensure_ascii=False), encoding="utf-8")
        tmp.replace(PREFS)

    def begin_drag(self, event):
        self.drag_offset = wx.GetMousePosition() - self.GetPosition()
        self.grip.CaptureMouse()

    def drag(self, event):
        if self.drag_offset is not None and event.Dragging():
            self.Move(wx.GetMousePosition() - self.drag_offset)

    def end_drag(self, event):
        self.drag_offset = None
        if self.grip.HasCapture():
            self.grip.ReleaseMouse()

    def toggle(self):
        self.small = not self.small
        self.set_layout_mode()
        self.save()

    def set_layout_mode(self):
        self.SetWindowStyleFlag(wx.BORDER_SIMPLE | wx.STAY_ON_TOP if self.small else self.expanded_style)
        self.tool_grid.SetCols(len(self.tools) if self.small else 3)
        self.expand.Show(self.small)
        self.grip.Show(self.small)
        self.card_area.Show(not self.small)
        self.action_row.GetSizer().ShowItems(not self.small)
        self.action_row.Show(not self.small)
        self.render()

    def render(self):
        self.panel.Freeze()
        try:
            self.cards.Clear(delete_windows=True)
            if self.small:
                size = self.panel.GetSizer().GetMinSize()
                self.SetClientSize(size)
                self.Layout()
                self.panel.Layout()
                return
            today = self.report.get("today")
            for name in self.order:
                bucket = self.report.get("days", {}).get(today, {}).get(name, {})
                rows = bucket.get("models", [])
                line = wx.BoxSizer(wx.HORIZONTAL)
                title = wx.StaticText(self.card_area, label=name)
                title.SetFont(title.GetFont().Bold())
                line.Add(title, 1, wx.ALIGN_CENTER_VERTICAL)
                line.Add(wx.StaticText(self.card_area, label="今日 " + compact(bucket.get("total", 0)) + " Token"), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
                more = button(self.card_area, "⋯", lambda n=name: self.manage(n))
                line.Add(more)
                self.cards.Add(line, 0, wx.EXPAND | wx.TOP, 4)
                text = self.quotas.get(name, "正在查询…")
                if rows:
                    text += "\n" + "  ·  ".join(f"{r['model']}  {compact(r['total'])}" for r in rows)
                detail = wx.StaticText(self.card_area, label=text)
                detail.Wrap(self.FromDIP(360))
                self.cards.Add(detail, 0, wx.EXPAND | wx.TOP | wx.BOTTOM, 4)
                self.cards.Add(wx.StaticLine(self.card_area), 0, wx.EXPAND | wx.TOP, 3)
            self.card_area.FitInside()
            display = wx.Display.GetFromWindow(self)
            area = wx.Display(display if display != wx.NOT_FOUND else 0).GetClientArea()
            height = min(self.cards.GetMinSize().height, max(90, area.height - self.FromDIP(180)))
            self.card_area.SetMinSize((-1, height))
            self.panel.Layout()
            self.SetClientSize((self.FromDIP(398), self.panel.GetSizer().GetMinSize().height))
            self.Layout()
        finally:
            self.panel.Thaw()

    def menu(self, choices):
        with wx.Menu() as menu:
            for label, fn in choices:
                item = menu.Append(wx.ID_ANY, label)
                menu.Bind(wx.EVT_MENU, lambda _, action=fn: wx.CallAfter(action), item)
            self.PopupMenu(menu)

    def manage(self, name):
        i = self.order.index(name)
        def change(target):
            self.order.remove(name)
            if target is not None:
                self.order.insert(target, name)
            self.save()
            self.render()
        choices = []
        if i:
            choices.append(("上移", lambda: change(i - 1)))
        if i < len(self.order) - 1:
            choices.append(("下移", lambda: change(i + 1)))
        self.menu(choices + [("移除卡片", lambda: change(None))])

    def add(self):
        def append(name):
            self.order.append(name)
            self.save()
            self.render()
            self.query(name)
        self.menu([(n, lambda name=n: append(name)) for n in QUOTA_SERVICES if n not in self.order]
                  or [("所有卡片均已显示", lambda: None)])

    def choose(self, name):
        with wx.FileDialog(self, "选择 " + name, wildcard="Windows 程序 (*.exe)|*.exe",
                           style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST) as dialog:
            if dialog.ShowModal() == wx.ID_OK:
                self.paths[name] = dialog.GetPath()
                self.save()
                self.tool_state()
                return True
        return False

    def activate(self, name):
        try:
            if not launcher.activate(name, self.paths, self.apps) and self.choose(name):
                launcher.activate(name, self.paths, self.apps)
        except OSError:
            wx.MessageBox("无法打开程序，请右键按钮重新选择可执行文件。", TITLE, parent=self)

    def tool_state(self):
        running = launcher.windows(self.paths)
        for name, control in self.tools.items():
            active = running.get(name)
            control.SetBackgroundColour("#80cfb5" if active else "#d6d8db")
            control.SetToolTip(name + (" · 已启动" if active else " · 未找到已打开的窗口") + " · 右键选择程序")
            control.Refresh()

    def job(self, key, work, done):
        if key in self.jobs or self.closing:
            return
        self.jobs.add(key)
        def finish(result, failed):
            if self.closing:
                return
            self.jobs.discard(key)
            if failed:
                self.status.SetLabel("读取失败，请刷新重试")
            else:
                done(result)
        def run():
            try:
                result = work()
            except Exception:
                wx.CallAfter(finish, None, True)
            else:
                wx.CallAfter(finish, result, False)
        threading.Thread(target=run, daemon=True).start()

    def query(self, name):
        def done(value):
            self.quotas[name] = value
            self.render()
        if not self.offline:
            self.job(name, lambda: quota.query(name), done)

    def refresh(self):
        def done(value):
            self.report = value
            errors = value["issues"]
            self.status.SetLabel("部分日志未同步" if errors else "")
            self.status.SetToolTip("、".join(errors))
            self.render()
            if self.stats:
                self.stats.report = self.report
                self.stats.render()
        self.status.SetLabel("同步用量中…")
        self.job("usage", lambda: read_report("sync", DB), done)
        for name in self.order:
            self.query(name)

    def statistics(self):
        if not self.stats:
            self.stats = Statistics(self)
            def closed(event):
                self.stats = None
                event.Skip()
            self.stats.Bind(wx.EVT_CLOSE, closed)
        self.stats.report = self.report
        self.stats.render()
        self.stats.Show()
        self.stats.Raise()

    def start_updater(self):
        try:
            self.updater = updater.installed_updater(
                lambda: wx.CallAfter(self.quit), lambda: not self.closing and "usage" not in self.jobs,
                self.prefs.get("automaticUpdates", True))
        except (OSError, ValueError, KeyError, AttributeError, TypeError):
            self.update_error = "更新组件无法启动，请重新安装 Windows 安装版。"

    def check_update(self):
        if self.updater:
            self.updater.check()
        elif self.update_error:
            wx.MessageBox(self.update_error, TITLE, wx.OK | wx.ICON_ERROR, self)
        else:
            answer = wx.MessageBox("便携版可手动下载新版。要打开发布页获取支持自动更新的安装版吗？",
                                   TITLE, wx.YES_NO | wx.ICON_QUESTION, self)
            if answer == wx.YES:
                wx.LaunchDefaultBrowser(updater.RELEASES)

    def set_automatic(self, enabled):
        self.updater.set_automatic(enabled)
        self.prefs["automaticUpdates"] = enabled
        self.save()

    def on_close(self, event):
        if event.CanVeto() and not self.closing and self.tray.IsIconInstalled():
            self.save()
            event.Veto()
            self.Hide()
        else:
            self.quit()

    def quit(self):
        if self.closing:
            return
        self.closing = True
        self.save()
        self.tools_timer.Stop()
        self.refresh_timer.Stop()
        if self.updater:
            self.updater.close()
            self.updater = None
        self.tray.RemoveIcon()
        self.tray.Destroy()
        self.Destroy()


def main(smoke=False):
    app = wx.App(False)
    checker = wx.SingleInstanceChecker("AgentDailyTools-" + wx.GetUserId())
    if checker.IsAnotherRunning() and not smoke:
        launcher.restore_panel(TITLE, RESTORE_PANEL_COMMAND)
        return
    frame = Board(offline=smoke)
    frame.Show()
    if not smoke:
        frame.start_updater()
    if smoke:
        menu = frame.tray.CreatePopupMenu()
        try:
            assert any(item.GetItemLabelText() == "检查更新…" for item in menu.GetMenuItems())
        finally:
            menu.Destroy()
        frame.tool_state()
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            file = home / ".claude/projects/demo/session.jsonl"
            file.parent.mkdir(parents=True)
            stamp = date.today().isoformat() + "T00:00:00"
            file.write_text(json.dumps({"type":"assistant", "timestamp":stamp, "message":{"id":"fixture",
                            "model":"deepseek-flash", "usage":{"input_tokens":120,"cache_read_input_tokens":60}}}))
            frame.report = read_report("sync", home / "history.db", home=home, isolate=True)
        for small in (True, False, True):
            if frame.small != small:
                frame.toggle()
            frame.render()
            positions = {control.GetPosition().y for control in frame.tools.values()}
            assert len(positions) == (1 if small else 2)
            assert frame.expand.IsShown() == small and frame.grip.IsShown() == small
            assert frame.card_area.IsShown() != small and frame.status.IsShown() != small
            assert all(control.IsShown() for control in frame.tools.values())
            if small:
                assert not frame.cards.GetItemCount()
                assert frame.GetClientSize().height < frame.FromDIP(70)
        frame.statistics()
        frame.stats.kind.SetStringSelection("DeepSeek")
        frame.stats.render()
        assert frame.stats.models.GetItemText(0) == "deepseek-flash"
        frame.stats.Close()
        wx.CallAfter(frame.quit)
    app.MainLoop()
