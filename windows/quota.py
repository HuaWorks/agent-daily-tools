import json
import os
import shutil
import subprocess
import tempfile
import threading
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener


class Direct(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def read_json(path):
    try:
        return json.loads(path.read_bytes())
    except (ValueError, OSError):
        return {}


def local_time(value):
    if not value:
        return ""
    if isinstance(value, (int, float)):
        stamp = datetime.fromtimestamp(value)
    else:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone()
    return stamp.strftime("%m/%d %H:%M")


def window(label, used, reset):
    if not isinstance(used, (float, int)) or not 0 <= used <= 100:
        return ""
    suffix = " · " + local_time(reset) + " 重置" if reset else ""
    return f"{label}剩余 {100 - used:.0f}%{suffix}"


def grok_quota():
    home = Path.home()
    exe = next((str(p) for p in (home / ".grok/bin/grok.exe", home / ".local/bin/grok.exe") if p.is_file()), None)
    exe = exe or shutil.which("grok.exe")
    if not exe:
        return "请安装 Grok CLI 并运行 grok login"
    with subprocess.Popen([exe, "agent", "stdio"], cwd=tempfile.gettempdir(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW) as proc:
        timer = threading.Timer(20, proc.kill)
        timer.start()
        try:
            def rpc(i, method, params):
                proc.stdin.write(json.dumps(dict(jsonrpc="2.0", id=i, method=method, params=params)).encode() + b"\n")
                proc.stdin.flush()
                for line in proc.stdout:
                    reply = json.loads(line)
                    if reply.get("id") == i:
                        if "error" in reply:
                            raise ValueError
                        return reply["result"]
                raise ValueError
            rpc(1, "initialize", {"protocolVersion": 1, "clientCapabilities": {}, "clientInfo": {"name":"DailyTools","version":"1"}})
            cfg = rpc(2, "_x.ai/billing", {})["config"]
            period = cfg.get("currentPeriod") or {}
            return window("订阅额度", cfg.get("creditUsagePercent"), period.get("end") or cfg.get("billingPeriodEnd"))
        finally:
            timer.cancel()
            proc.kill()


def query(name):
    try:
        if name == "Grok":
            return grok_quota() or "当前账号未返回额度"
        headers = {"Accept": "application/json"}
        if name == "Codex":
            root = Path(os.getenv("CODEX_HOME") or Path.home() / ".codex")
            login = read_json(root / "auth.json").get("tokens") or {}
            token = login.get("access_token")
            if login.get("account_id"):
                headers["ChatGPT-Account-Id"] = login["account_id"]
            headers["User-Agent"] = "codex-cli"
            url = "https://chatgpt.com/backend-api/wham/usage"
        elif name == "Claude":
            root = Path(os.getenv("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
            token = (read_json(root / ".credentials.json").get("claudeAiOauth") or {}).get("accessToken")
            headers["anthropic-beta"] = "oauth-2025-04-20"
            url = "https://api.anthropic.com/api/oauth/usage"
        elif name in ("DeepSeek", "MiMo"):
            key = "DEEPSEEK_API_KEY" if name == "DeepSeek" else "MIMO_API_KEY"
            token = os.getenv(key)
            if not token:
                return f"请设置环境变量 {key} 后重开面板"
            url = ("https://api.deepseek.com/user/balance" if name == "DeepSeek" else
                   "https://token-plan-cn.xiaomimimo.com/v1/platform/token_plan")
        else:
            return "未知服务"
        if not token:
            return "未读取到登录文件，请先登录 " + name
        headers["Authorization"] = "Bearer " + token
        def get(endpoint):
            with build_opener(Direct()).open(Request(endpoint, headers=headers), timeout=10) as response:
                return json.load(response)
        data = get(url)
        if name == "DeepSeek":
            return " · ".join(f"{b['currency']} {b['total_balance']}" for b in data["balance_infos"]) or "未返回余额"
        if name == "MiMo":
            plan = data["quota"]
            return f"剩余 {plan['remaining_credits']:,} / {plan['total_credits']:,} 积分"
        result = []
        if name == "Claude":
            for k, label in (("five_hour","5 小时"), ("seven_day","每周")):
                slot = data.get(k) or {}
                result.append(window(label, slot.get("utilization"), slot.get("resets_at")))
        else:
            for k, label in (("primary_window","主额度"), ("secondary_window","次额度")):
                slot = (data.get("rate_limit") or {}).get(k) or {}
                label = {18000:"5 小时", 604800:"每周"}.get(slot.get("limit_window_seconds"), label)
                result.append(window(label, slot.get("used_percent"), slot.get("reset_at")))
            try:
                headers["OpenAI-Beta"] = "codex-1"
                entries = get("https://chatgpt.com/backend-api/wham/rate-limit-reset-credits")["credits"]
                available = [entry for entry in entries if entry.get("status") == "available" and
                             (not entry.get("expires_at") or datetime.fromisoformat(entry["expires_at"].replace("Z", "+00:00")).timestamp() > datetime.now().timestamp())]
                expiries = sorted(local_time(entry["expires_at"]) for entry in available if entry.get("expires_at"))
                result.append(f"可用重置 {len(available)} 次" + (" · 到期 " + "、".join(expiries) if expiries else ""))
            except (OSError, ValueError, TypeError, KeyError):
                pass
        return "\n".join(filter(None, result)) or "当前账号未返回额度"
    except HTTPError as error:
        return {401:"登录或密钥已失效", 403:"服务拒绝了额度查询", 429:"请求受限，请稍后刷新"}.get(error.code, f"查询失败（HTTP {error.code}）")
    except (OSError, URLError, ValueError, TypeError, KeyError, AttributeError):
        return "暂时无法读取额度，请检查登录和网络"
