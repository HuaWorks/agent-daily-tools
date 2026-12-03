import json
from compression import zstd
from datetime import date, datetime, timedelta
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import quota
from usage import history, service, sync


class WindowsUsageTests(unittest.TestCase):
    def test_persistence_and_cross_day_deduplication(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            db = home / "app/usage.sqlite3"
            today = date.today()
            yesterday = today - timedelta(days=1)
            source = home / ".claude/projects/test/turn.jsonl"
            source.parent.mkdir(parents=True)
            def message(key, day, total):
                return json.dumps(dict(type="assistant", timestamp=day.isoformat() + "T12:00:00",
                                       message=dict(model="deepseek-flash", id=key, usage=dict(input_tokens=total, cache_read_input_tokens=3))))
            source.write_text(message("1", yesterday, 8) + "\n" + message("1", yesterday, 8))
            self.assertEqual(sync(db, home, {}, yesterday), [])
            source.write_text(message("1", yesterday, 8) + "\n" + message("2", today, 12))
            self.assertEqual(sync(db, home, {}, today), [])
            self.assertEqual(sync(db, home, {}, today), [])
            source.unlink()
            self.assertEqual(history(db), [(str(today), "deepseek-flash", 15, 3), (str(yesterday), "deepseek-flash", 11, 3)])
            self.assertEqual(service("deepseek-flash"), "DeepSeek")

    def test_compression_replayed_codex_and_partial_sources(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            db = home / "usage.sqlite3"
            folder = home / ".codex/sessions"
            folder.mkdir(parents=True)
            stamp = datetime.now().astimezone().isoformat()
            rows = [("turn_context", {"model":"gpt-test"}),
                    ("token_usage_record", {"response_id":"test", "thread_token_usage":{"total_tokens":18},
                                            "usage":{"total_tokens":18, "cached_input_tokens":2}}),
                    ("event_msg", {"type":"token_count","info":{"total_token_usage":{"total_tokens":18},
                                                               "last_token_usage":{"total_tokens":18}}})]
            raw = b"\n".join(json.dumps(dict(timestamp=stamp,type=kind,payload=payload)).encode() for kind, payload in rows)
            (folder / "rollout-a.jsonl").write_bytes(raw)
            (folder / "rollout-b.jsonl.zst").write_bytes(zstd.compress(raw))
            (folder / "rollout-c.jsonl.zst").write_bytes(b"broken")
            self.assertEqual(sync(db, home, {}), ["Codex"])
            self.assertEqual(history(db), [(str(date.today()), "gpt-test", 18, 2)])

    def test_balance_and_reset(self):
        from io import BytesIO
        with patch.dict("os.environ", {"DEEPSEEK_API_KEY":"fixture"}), patch("quota.build_opener") as opener:
            opener.return_value.open.return_value = BytesIO(b'{"balance_infos":[{"currency":"CNY","total_balance":"7.50"}]}')
            self.assertEqual(quota.query("DeepSeek"), "CNY 7.50")
            request = opener.return_value.open.call_args.args[0]
            self.assertEqual(request.full_url, "https://api.deepseek.com/user/balance")
        self.assertEqual(quota.window("每周", 60, None), "每周剩余 40%")
