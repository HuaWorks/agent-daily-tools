"""Mirror quotas, today's tokens and the shortcut tools to the ESP32 desk display over Bluetooth LE.

Same protocol as Sources/Features/Display/DisplaySync.swift. Messages are single-line JSON
written to RX (split by MTU) and answered on TX notifications:
    {"cmd":"pair","code":"123456"}                          -> {"pair":"ok","key":"<hex>"}
    {"cmd":"snap","seq":N,"body":"<snapshot>","sig":"<hex>"} -> {"ok":N} | {"err":"auth"}
sig = HMAC-SHA256(key, f"{seq}\\n{body}"), seq is a millisecond timestamp and must increase.
Tapping a tool on the display sends an unsolicited TX line:
    {"open":"Codex","nonce":N,"n":K,"sig":"<hex>"}, sig = HMAC-SHA256(key, f"open\\n{N}\\n{K}\\nCodex")
where N is one of our recent snap seqs and K a counter, so a recorded tap cannot be replayed.
Bluetooth runs on its own thread and asyncio loop so the wx UI never waits on it.
"""
import asyncio
import hashlib
import hmac
import json
import re
import threading
import time
from datetime import datetime

SERVICE = "6e1f0001-5a8c-4d3a-9b1e-3c7a2f9d4b10"
RX = "6e1f0002-5a8c-4d3a-9b1e-3c7a2f9d4b10"
TX = "6e1f0003-5a8c-4d3a-9b1e-3c7a2f9d4b10"
KEY_TARGET = "Agent Daily Tools/Display pairing key"
HEARTBEAT = 60  # seconds; the display shows Offline after 150 s without data
MIN_INTERVAL = 5  # seconds between sends when the data keeps changing (the panel re-renders often)

LABELS = (("5 小时", "5h"), ("每周", "Week"), ("每天", "Day"), ("每月", "Month"), ("主额度", "Main"), ("次额度", "2nd"))
NAMES = {"智谱 GLM Coding Plan": "Zhipu"}
# Icon names in the firmware (main/tool_icons.cpp), same as the macOS Tool.iconName.
ICONS = {"Claude Code": "claude", "Codex": "codex", "DeepSeek Harness": "deepseek", "Cursor": "cursor",
         "Antigravity": "antigravity", "ZCode": "zcode"}


def ascii_label(label):
    """The display only has Latin fonts, so window labels are mapped to short English names."""
    for zh, en in LABELS:
        label = label.replace(zh, en)
    label = re.sub(r"\s+", " ", re.sub(r"[^\x20-\x7e]", " ", label)).strip(" ·")
    if not label:
        return "Quota"
    return label.split(" ")[-1] if len(label) > 6 else label


def quota_entry(name, text):
    """Convert one card's text from quota.query into the display's quota entry."""
    windows, note = [], ""
    for line in (text or "").splitlines():
        for label, remain in re.findall(r"(.*?)剩余 (\d+(?:\.\d+)?)%", line):
            windows.append({"label": ascii_label(label), "remain": float(remain)})
        plan = re.match(r"剩余 ([\d,]+) / ([\d,]+) 积分", line)
        if plan:
            left, total = (int(n.replace(",", "")) for n in plan.groups())
            if total:
                windows.append({"label": "Quota", "remain": round(left * 100 / total, 1)})
        balance = re.match(r"([A-Z]{3}) (\d[\d.,]*)", line)
        if balance and not note:
            note = f"Balance {balance.group(1)} {balance.group(2)}"
    return {"name": NAMES.get(name, name), "ok": bool(windows or note), "windows": windows, "note": note}


def snapshot(report, quotas, order, shortcuts=(), running=()):
    """The display's data model: see main/snapshot.hpp in the firmware.

    shortcuts is the panel's tool order; running the tools with an open window. Windows only
    knows whether a tool is running, not whether it is working or waiting for a reply.
    """
    result = {"v": 1, "updated": datetime.now().strftime("%H:%M")}
    day = (report or {}).get("days", {}).get((report or {}).get("today"), {})
    if day:
        total = day.get("all", {})
        services = sorted(({"name": k, "total": v["total"]} for k, v in day.items() if k != "all" and v.get("total")),
                          key=lambda s: -s["total"])
        result["tokens"] = {"total": total.get("total", 0), "cache": total.get("cacheRead", 0), "services": services}
    entries = [quota_entry(name, quotas[name]) for name in order if name in quotas]
    if entries:
        result["quotas"] = entries
    result["apps"] = [{"name": name, "icon": ICONS.get(name, ""), "state": "running" if name in running else "closed"}
                      for name in shortcuts]
    return result


def sign(key_hex, seq, body):
    return hmac.new(bytes.fromhex(key_hex), f"{seq}\n{body}".encode(), hashlib.sha256).hexdigest()


def open_is_signed(key_hex, nonce, counter, name, sig):
    expected = hmac.new(bytes.fromhex(key_hex), f"open\n{nonce}\n{counter}\n{name}".encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, str(sig))


class DisplaySync:
    """Keeps one Bluetooth connection to the display while enabled or pairing.

    on_change() is called from the Bluetooth thread whenever status_text() may have changed;
    wrap it with wx.CallAfter. load_key/save_key read and write the pairing key (hex string).
    on_open(name) is called from the Bluetooth thread when the display asks to open a tool.
    """

    def __init__(self, on_change, load_key, save_key, on_open=lambda _name: None):
        self.on_change, self.load_key, self.save_key, self.on_open = on_change, load_key, save_key, on_open
        self.recent_seqs = []  # nonces the display may use for "open" requests
        self.used_opens = set()  # (nonce, counter) already acted on
        self.enabled = False
        self.status = "off"  # off, bluetooth-off, searching, connected, rejected
        self.last_sync = None
        self.latest = None
        self.pair_request = None  # (code, callback)
        self.loop = asyncio.new_event_loop()
        self.wake = None
        self.closing = False
        threading.Thread(target=self.loop.run_forever, daemon=True).start()
        asyncio.run_coroutine_threadsafe(self.main(), self.loop)

    # ---- called from the UI thread

    def set_enabled(self, enabled):
        self.enabled = enabled
        self.notify()

    def update(self, data):
        """Hand over the latest snapshot; it is sent shortly after (coalescing bursts)."""
        self.latest = data
        self.notify()

    def pair(self, code, callback):
        """callback(None) on success, otherwise callback(message); called on the Bluetooth thread."""
        code = "".join(ch for ch in code if ch.isdigit())
        if len(code) != 6:
            callback("请输入屏幕上的 6 位数字配对码")
            return
        self.pair_request = (code, callback)
        self.notify()

    def paired(self):
        try:
            return bool(self.load_key())
        except OSError:
            return False

    def status_text(self):
        if self.status == "connected":
            if not self.paired():
                return "已连接，尚未配对"
            return "已连接" + (f" · {self.last_sync:%H:%M} 已同步" if self.last_sync else "")
        return {"off": "未开启", "bluetooth-off": "找不到可用的蓝牙，请确认蓝牙已打开",
                "searching": "正在寻找屏幕…", "rejected": "配对已失效，请重新配对屏幕"}[self.status]

    def close(self):
        self.closing = True
        self.notify()

    # ---- Bluetooth thread

    def notify(self):
        if self.wake:
            self.loop.call_soon_threadsafe(self.wake.set)

    def set_status(self, status):
        if status != self.status:
            self.status = status
            self.on_change()

    async def main(self):
        self.wake = asyncio.Event()
        while not self.closing:
            if not (self.enabled or self.pair_request):
                self.set_status("off")
                await self.wake.wait()
                self.wake.clear()
                continue
            try:
                await self.session()
            except Exception as error:  # Bluetooth adapter missing or off, connection dropped, ...
                if self.pair_request:
                    self.finish_pairing("没有找到屏幕。请确认屏幕通电、在电脑旁边，并且蓝牙已打开")
                self.set_status("bluetooth-off" if "adapter" in str(error).lower() or "radio" in str(error).lower()
                                else "searching")
                await asyncio.sleep(5)

    async def session(self):
        from bleak import BleakClient, BleakScanner

        if self.status != "rejected":
            self.set_status("searching")
        device = await BleakScanner.find_device_by_filter(
            lambda _d, adv: SERVICE in [u.lower() for u in adv.service_uuids], timeout=10)
        if not device:
            if self.pair_request:
                self.finish_pairing("没有找到屏幕。请确认屏幕通电、在电脑旁边，并且正显示配对码")
            return
        gone = asyncio.Event()
        async with BleakClient(device, disconnected_callback=lambda _c: self.loop.call_soon_threadsafe(gone.set)) as client:
            link = Link(client, self.handle_open)
            await client.start_notify(TX, link.on_notify)
            if self.status != "rejected":
                self.set_status("connected")
            sent = 0.0
            while not gone.is_set() and not self.closing and (self.enabled or self.pair_request):
                self.wake.clear()
                if self.pair_request:
                    await self.do_pair(link)
                wait = HEARTBEAT
                if self.enabled and self.latest and self.paired():
                    # Changed data goes out at most every MIN_INTERVAL; unchanged data as a heartbeat.
                    due = sent + (MIN_INTERVAL if self.latest is not link.sent else HEARTBEAT)
                    if time.time() >= due:
                        await self.send(link)
                        sent = time.time()
                    else:
                        wait = due - time.time()
                try:
                    await asyncio.wait_for(self.wake.wait(), wait)
                except asyncio.TimeoutError:
                    pass

    async def do_pair(self, link):
        code, _ = self.pair_request
        answer = await link.request({"cmd": "pair", "code": code})
        if answer and answer.get("pair") == "ok" and len(answer.get("key", "")) == 64:
            try:
                self.save_key(answer["key"])
            except OSError:
                self.finish_pairing("无法把配对密钥保存到 Windows 凭据管理器")
                return
            self.enabled = True
            self.status = "connected"
            link.sent = None
            self.finish_pairing(None)
        elif answer and answer.get("reason") == "not_pairing":
            self.finish_pairing("屏幕不在配对模式。请长按屏幕 2 秒，出现配对码后重试")
        elif answer:
            self.finish_pairing("配对码不正确，请核对屏幕上的数字")
        else:
            self.finish_pairing("屏幕没有响应，请重试")

    def finish_pairing(self, failure):
        _, callback = self.pair_request
        self.pair_request = None
        callback(failure)
        self.on_change()

    async def send(self, link):
        data = self.latest
        data = dict(data, updated=datetime.now().strftime("%H:%M"))
        body = json.dumps(data, separators=(",", ":"))
        seq = int(time.time() * 1000)
        self.recent_seqs = [*self.recent_seqs, seq][-10:]
        self.used_opens = {used for used in self.used_opens if used[0] in self.recent_seqs}
        answer = await link.request({"cmd": "snap", "seq": seq, "body": body, "sig": sign(self.load_key(), seq, body)})
        link.sent = self.latest
        if answer and answer.get("err") == "auth":
            self.set_status("rejected")
        elif answer and "ok" in answer:
            self.last_sync = datetime.now()
            self.status = "connected"
            self.on_change()
            return True
        return False


    def handle_open(self, request):
        """The display asks to open or switch to one of the shortcut tools."""
        try:
            name, nonce, counter = request["open"], int(request["nonce"]), int(request["n"])
            key = self.load_key()
        except (KeyError, TypeError, ValueError, OSError):
            return
        if (not key or nonce not in self.recent_seqs or (nonce, counter) in self.used_opens
                or not open_is_signed(key, nonce, counter, name, request.get("sig", ""))):
            return
        self.used_opens.add((nonce, counter))
        self.on_open(name)


class Link:
    """Line-based request/response over the RX and TX characteristics."""

    def __init__(self, client, on_open=lambda _request: None):
        self.client = client
        self.on_open = on_open
        self.pending = b""
        self.replies = asyncio.Queue()
        self.sent = None

    def on_notify(self, _sender, data):
        self.pending += bytes(data)
        *lines, self.pending = self.pending.split(b"\n")
        for line in lines:
            try:
                message = json.loads(line)
            except ValueError:
                continue
            # Taps on the display arrive unsolicited; everything else answers our last request.
            if isinstance(message, dict) and "open" in message:
                self.on_open(message)
            else:
                self.replies.put_nowait(message)

    async def request(self, message, timeout=10):
        while not self.replies.empty():
            self.replies.get_nowait()
        data = (json.dumps(message, separators=(",", ":")) + "\n").encode()
        chunk = max(20, self.client.mtu_size - 3)
        for i in range(0, len(data), chunk):
            await self.client.write_gatt_char(RX, data[i:i + chunk], response=True)
        try:
            return await asyncio.wait_for(self.replies.get(), timeout)
        except asyncio.TimeoutError:
            return None
