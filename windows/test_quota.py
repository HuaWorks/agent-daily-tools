import unittest
from unittest.mock import patch

import quota


class QuotaTests(unittest.TestCase):
    def test_balance_and_reset(self):
        from io import BytesIO
        with patch.dict("os.environ", {"DEEPSEEK_API_KEY":"fixture"}), patch("quota.build_opener") as opener:
            opener.return_value.open.return_value = BytesIO(b'{"balance_infos":[{"currency":"CNY","total_balance":"7.50"}]}')
            self.assertEqual(quota.query("DeepSeek"), "CNY 7.50")
            request = opener.return_value.open.call_args.args[0]
            self.assertEqual(request.full_url, "https://api.deepseek.com/user/balance")
        self.assertEqual(quota.window("每周", 60, None), "每周剩余 40%")
