import json
import math
import os
import shutil
import subprocess
import tempfile
import threading
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

import provider_keys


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


class GrokQueryError(ValueError):
    pass


def grok_rpc_error(error):
    if error.get("code") == -32601:
        return "请更新 Grok CLI 以读取订阅额度"
    reason = " ".join(value.lower() for value in (error.get("message"), error.get("data")) if isinstance(value, str))
    if any(text in reason for text in ("error sending request", "connection refused", "connect tunnel failed", "timed out")):
        return "无法连接 Grok 额度服务，请检查网络或代理后刷新"
    if any(text in reason for text in ("auth", "sign in", "login", "credentials", "401")):
        return "请先运行 grok login 登录 Grok，再刷新看板"
    return "Grok CLI 查询订阅额度失败，请稍后刷新"


def decode_grok(response):
    invalid = "Grok 未返回可识别的订阅额度"
    cfg = response.get("config") if isinstance(response, dict) else None
    if not isinstance(cfg, dict):
        raise GrokQueryError(invalid)

    def number(value):
        if type(value) not in (int, float) or not math.isfinite(value):
            raise GrokQueryError(invalid)
        return value

    def cents(value):
        if value is None:
            return None
        if not isinstance(value, dict):
            raise GrokQueryError(invalid)
        return number(value.get("val", 0))

    period = cfg.get("currentPeriod")
    period = period if isinstance(period, dict) else {}
    label = {"USAGE_PERIOD_TYPE_WEEKLY": "每周", "USAGE_PERIOD_TYPE_MONTHLY": "每月"}.get(period.get("type"), "订阅额度")
    reset = None
    for stamp in (period.get("end"), cfg.get("billingPeriodEnd")):
        if isinstance(stamp, str):
            try:
                datetime.fromisoformat(stamp.replace("Z", "+00:00"))
                reset = stamp
                break
            except ValueError:
                pass
    if cfg.get("creditUsagePercent") is not None:
        used = number(cfg["creditUsagePercent"])
    else:
        limit = cents(cfg.get("monthlyLimit"))
        spent = cents(cfg.get("used")) or 0
        if limit is not None and limit > 0:
            used = spent / limit * 100
        elif label != "订阅额度" and reset and spent == 0 and limit is None:
            used = 0
        else:
            raise GrokQueryError(invalid)
    return window(label, min(100, max(0, used)), reset)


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
                            raise GrokQueryError(grok_rpc_error(reply["error"]))
                        return reply["result"]
                raise GrokQueryError("Grok CLI 查询中断或超时，请稍后刷新")
            rpc(1, "initialize", {"protocolVersion": 1, "clientCapabilities": {}, "clientInfo": {"name":"DailyTools","version":"1"}})
            return decode_grok(rpc(2, "_x.ai/billing", {}))
        except GrokQueryError as error:
            return str(error)
        finally:
            timer.cancel()
            proc.kill()


def decode_antigravity(output):
    periods = {"Weekly Limit Remaining": "每周", "5-Hour Limit Remaining": "5 小时",
               "5 Hour Limit Remaining": "5 小时"}
    rows = []
    for line in output.splitlines():
        fields = [field.strip() for field in line.split("\t")]
        if len(fields) not in (3, 4) or not all(fields[:2]) or not fields[2].endswith("%"):
            continue
        try:
            remaining = float(fields[2][:-1])
        except ValueError:
            continue
        if not 0 <= remaining <= 100:
            continue
        try:
            reset = local_time(fields[3]) if len(fields) == 4 else ""
        except ValueError:
            reset = ""
        period = periods.get(fields[1], fields[1])
        suffix = f" · {reset} 重置" if reset else ""
        percent = f"{remaining:.1f}".rstrip("0").rstrip(".")
        rows.append(f"{fields[0]} · {period}剩余 {percent}%{suffix}")
    return "\n".join(rows)


def antigravity_quota():
    local = Path.home() / ".local/bin/agy.exe"
    exe = str(local) if local.is_file() else shutil.which("agy.exe")
    if not exe:
        return "请安装 Antigravity CLI，运行 agy 登录后刷新"
    unavailable = "Antigravity 未返回额度，请打开 agy 确认已登录并检查网络"
    try:
        result = subprocess.run([exe, "--print", "/usage", "--print-timeout", "15s"],
                                cwd=tempfile.gettempdir(), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, encoding="utf-8", errors="replace", timeout=20,
                                creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return unavailable
    return (decode_antigravity(result.stdout) if result.returncode == 0 else "") or unavailable


def zhipu_claude_key(settings):
    env = settings.get("env") if isinstance(settings, dict) else None
    if not isinstance(env, dict) or not isinstance(env.get("ANTHROPIC_BASE_URL"), str):
        return None
    try:
        url = urlsplit(env["ANTHROPIC_BASE_URL"])
        if (url.scheme != "https" or url.hostname != "open.bigmodel.cn" or
                url.username is not None or url.password is not None or url.port not in (None, 443) or
                url.path not in ("/api/anthropic", "/api/anthropic/")):
            return None
    except ValueError:
        return None
    for field in ("ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_API_KEY"):
        key = env.get(field)
        if isinstance(key, str) and key and not any(char.isspace() for char in key):
            return key
    return None


def zhipu_windows(response):
    rows = []
    for entry in (response.get("data") or {}).get("limits") or []:
        kind = entry.get("type")
        if kind in ("TOKENS_LIMIT", "CREDIT_LIMIT"):
            label = {(3, 5): "5 小时", (6, 1): "每周"}.get((entry.get("unit"), entry.get("number")), "模型额度")
        elif kind == "TIME_LIMIT":
            label = "工具调用"
        else:
            continue
        reset = entry.get("nextResetTime")
        reset = reset / 1000 if isinstance(reset, (int, float)) and 0 < reset < 253402300800000 else None
        rows.append(window(label, entry.get("percentage"), reset))
    return "\n".join(filter(None, rows))


def query(name):
    try:
        if name == "Antigravity":
            return antigravity_quota()
        if name == "Grok":
            return grok_quota() or "当前账号未返回额度"
        headers = {"Accept": "application/json"}
        if name in provider_keys.PROVIDERS:
            try:
                token = provider_keys.load(name) or os.getenv(provider_keys.PROVIDERS[name])
            except OSError:
                return "无法读取 Windows 凭据，请右键卡片重新设置 API Key"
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
        elif name == "智谱 GLM Coding Plan":
            root = Path(os.getenv("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
            token = token or zhipu_claude_key(read_json(root / "settings.json"))
            if not token:
                return "请右键卡片设置国内个人 Coding Plan 的 API Key"
            url = "https://open.bigmodel.cn/api/monitor/usage/quota/limit"
        elif name in ("DeepSeek", "MiMo"):
            if not token:
                return "请右键卡片设置 API Key"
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
        if name == "智谱 GLM Coding Plan":
            return zhipu_windows(data) or "智谱未返回额度，请确认 API Key 对应国内个人 Coding Plan"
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
