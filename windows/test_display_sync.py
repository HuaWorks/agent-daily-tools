import hashlib
import hmac
import json
import unittest

import display_sync
import quota


class DisplaySyncTests(unittest.TestCase):
    def test_quota_text_becomes_display_entries(self):
        claude = quota.window("5 小时", 6, 1765100000) + "\n" + quota.window("每周", 3, None)
        self.assertEqual(display_sync.quota_entry("Claude", claude), {
            "name": "Claude", "ok": True, "note": "",
            "windows": [{"label": "5h", "remain": 94.0}, {"label": "Week", "remain": 97.0}],
        })
        antigravity = quota.window("Gemini Models · 每周", 0, None)
        self.assertEqual(display_sync.quota_entry("Antigravity", antigravity)["windows"],
                         [{"label": "Week", "remain": 100.0}])
        self.assertEqual(display_sync.quota_entry("DeepSeek", "CNY 35.84 · USD 1.00"),
                         {"name": "DeepSeek", "ok": True, "windows": [], "note": "Balance CNY 35.84"})
        mimo = display_sync.quota_entry("MiMo", "剩余 127,779,910,816 / 132,000,000,000 积分")
        self.assertEqual(mimo["windows"], [{"label": "Quota", "remain": 96.8}])
        zhipu = display_sync.quota_entry("智谱 GLM Coding Plan", "请右键卡片设置国内个人 Coding Plan 的 API Key")
        self.assertEqual(zhipu, {"name": "Zhipu", "ok": False, "windows": [], "note": ""})

    def test_labels_stay_short_and_ascii(self):
        self.assertEqual(display_sync.ascii_label("工具调用"), "Quota")
        self.assertEqual(display_sync.ascii_label("模型额度"), "Quota")
        self.assertEqual(display_sync.ascii_label("Gemini Models · 每周"), "Week")
        self.assertEqual(display_sync.ascii_label("每天"), "Day")

    def test_snapshot_uses_today_and_card_order(self):
        report = {"today": "2026-12-07", "days": {"2026-12-07": {
            "all": {"total": 300, "cacheRead": 120},
            "Claude": {"total": 100, "cacheRead": 20},
            "Codex": {"total": 200, "cacheRead": 100},
            "Grok": {"total": 0, "cacheRead": 0},
        }}}
        quotas = {"Codex": quota.window("每周", 2, None), "DeepSeek": "CNY 7.50"}
        result = display_sync.snapshot(report, quotas, ["DeepSeek", "Claude", "Codex"])
        self.assertEqual(result["v"], 1)
        self.assertEqual(result["tokens"], {"total": 300, "cache": 120, "services": [
            {"name": "Codex", "total": 200}, {"name": "Claude", "total": 100}]})
        self.assertEqual([q["name"] for q in result["quotas"]], ["DeepSeek", "Codex"])
        self.assertNotIn("quotas", display_sync.snapshot(report, {}, ["Codex"]))
        self.assertNotIn("tokens", display_sync.snapshot({}, quotas, ["Codex"]))

    def test_signature_matches_firmware_format(self):
        key = "ab" * 32
        body = json.dumps({"v": 1}, separators=(",", ":"))
        expected = hmac.new(bytes.fromhex(key), b'1765100000000\n{"v":1}', hashlib.sha256).hexdigest()
        self.assertEqual(display_sync.sign(key, 1765100000000, body), expected)

    def test_snapshot_lists_shortcut_tools(self):
        result = display_sync.snapshot({}, {}, [], ["Codex", "Claude Code"], {"Claude Code": (1, "claude.exe")})
        self.assertEqual(result["apps"], [
            {"name": "Codex", "icon": "codex", "state": "closed"},
            {"name": "Claude Code", "icon": "claude", "state": "running"}])

    def test_open_requests_need_signature_fresh_nonce_and_no_replay(self):
        key = "cd" * 32
        opened = []
        sync = display_sync.DisplaySync(lambda: None, lambda: key, lambda _key: None, opened.append)
        try:
            sync.recent_seqs = [1765100000000]
            sig = hmac.new(bytes.fromhex(key), b"open\n1765100000000\n1\nCodex", hashlib.sha256).hexdigest()
            request = {"open": "Codex", "nonce": 1765100000000, "n": 1, "sig": sig}
            sync.handle_open(dict(request, sig="00" * 32))
            sync.handle_open(dict(request, nonce=1765099999999))
            sync.handle_open(request)
            sync.handle_open(request)  # replayed
            self.assertEqual(opened, ["Codex"])
        finally:
            sync.close()

    def test_disabled_sync_never_loads_bluetooth(self):
        sync = display_sync.DisplaySync(lambda: None, lambda: None, lambda _key: None)
        try:
            self.assertEqual(sync.status_text(), "未开启")
            self.assertFalse(sync.paired())
            failures = []
            sync.pair("12a", failures.append)
            self.assertEqual(failures, ["请输入屏幕上的 6 位数字配对码"])
        finally:
            sync.close()


if __name__ == "__main__":
    unittest.main()
