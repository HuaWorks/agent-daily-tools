import os
import unittest
from unittest.mock import patch

import quota


class QuotaTests(unittest.TestCase):
    @patch("quota.provider_keys.load", return_value=None)
    def test_balance_and_reset(self, _load):
        from io import BytesIO
        with patch.dict("os.environ", {"DEEPSEEK_API_KEY":"fixture"}), patch("quota.build_opener") as opener:
            opener.return_value.open.return_value = BytesIO(b'{"balance_infos":[{"currency":"CNY","total_balance":"7.50"}]}')
            self.assertEqual(quota.query("DeepSeek"), "CNY 7.50")
            request = opener.return_value.open.call_args.args[0]
            self.assertEqual(request.full_url, "https://api.deepseek.com/user/balance")
        self.assertEqual(quota.window("每周", 60, None), "每周剩余 40%")

    def test_panel_key_takes_precedence(self):
        from io import BytesIO
        with patch.dict("os.environ", {"DEEPSEEK_API_KEY": "env-fixture"}), \
                patch("quota.provider_keys.load", return_value="card-fixture"), patch("quota.build_opener") as opener:
            opener.return_value.open.return_value = BytesIO(b'{"balance_infos":[]}')
            quota.query("DeepSeek")
            request = opener.return_value.open.call_args.args[0]
            self.assertEqual(request.get_header("Authorization"), "Bearer card-fixture")

    @unittest.skipUnless(os.name == "nt", "requires Windows Credential Manager")
    def test_windows_card_key_round_trip(self):
        import ctypes
        from ctypes import wintypes
        from uuid import uuid4
        import provider_keys

        target = "Agent Daily Tools/Test/" + uuid4().hex
        with patch.object(provider_keys, "target", return_value=target):
            self.assertIsNone(provider_keys.load("DeepSeek"))
            try:
                provider_keys.save("DeepSeek", "first-fixture")
                provider_keys.save("DeepSeek", "second-fixture")
                self.assertEqual(provider_keys.load("DeepSeek"), "second-fixture")
            finally:
                delete = ctypes.WinDLL("advapi32").CredDeleteW
                delete.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
                delete(target, 1, 0)
