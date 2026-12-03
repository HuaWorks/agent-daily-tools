"""Read native agent logs and retain deduplicated daily usage in local SQLite."""
import hashlib
import json
import os
import sqlite3
from compression import zstd
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

SERVICES = ("Codex", "Claude", "DeepSeek", "Grok", "MiMo")


def service(model):
    parts = model.lower().split("/")
    name = parts[-1]
    for prefix, kind in (("claude", "Claude"), ("deepseek", "DeepSeek"), ("grok", "Grok"),
                         ("cursor-grok-", "Grok"), ("mimo", "MiMo"), ("codex", "Codex"), ("gpt-", "Codex")):
        if name.startswith(prefix):
            return kind
    if name.split("-")[0] in ("o1", "o3", "o4"):
        return "Codex"
    return {"openai": "Codex", "anthropic": "Claude", "deepseek": "DeepSeek"}.get(
        parts[-2] if len(parts) > 1 else "", "其他")


def local_date(raw):
    if isinstance(raw, (float, int)):
        return datetime.fromtimestamp(raw / 1000 if raw > 100_000_000_000 else raw).date()
    if isinstance(raw, str):
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone().date()
    return None


def lines(path):
    if path.suffix in (".zst", ".zstd"):
        stream = zstd.open(path, "rb")
    else:
        stream = path.open("rb")
    with stream:
        for line in stream:
            try:
                row = json.loads(line)
            except (ValueError, UnicodeError):
                continue  # A live file can end in a partial record.
            if isinstance(row, dict):
                yield row


def log_events(path, kind):
    if kind == "Grok":
        root = json.loads(path.read_bytes())
        for index, turn in enumerate(root.get("turns", [])):
            stamp, total = turn.get("endedAt"), turn.get("totalTokens")
            key = f"grok/{root.get('sessionId', path.parent.name)}/{turn.get('turn', index)}"
            models = turn.get("modelUsage") or {}
            counts = {m: v.get("totalTokens") for m, v in models.items() if isinstance(v, dict)}
            if counts and len(counts) == len(models) and all(isinstance(n, int) and n >= 0 for n in counts.values()) and sum(counts.values()) == total:
                for model, count in counts.items():
                    yield key + "/" + model, stamp, model, count, 0
            else:
                model = next(iter(models)) if len(models) == 1 else "Grok" if models else turn.get("primaryModelId", "Grok")
                yield key, stamp, model, total, turn.get("cachedInputTokens", 0)
        return
    model, session = None, path.name.split(".jsonl")[0]
    explicit, legacy = set(), {}
    for row in lines(path):
        event, stamp = row.get("type"), row.get("timestamp")
        if kind == "Codex":
            p = row.get("payload") or {}
            if event == "session_meta":
                session = p.get("id", session)
                model = p.get("model", model)
            elif event == "turn_context":
                model = p.get("model", model)
            elif event == "token_usage_record":
                u = p.get("usage") or {}
                cumulative = (p.get("thread_token_usage") or {}).get("total_tokens")
                if cumulative is not None:
                    explicit.add(cumulative)
                key = p.get("response_id") or f"{session}/{cumulative if cumulative is not None else u.get('total_tokens')}/{stamp}"
                yield "codex/" + key, stamp, p.get("model") or model or "Codex", u.get("total_tokens"), u.get("cached_input_tokens", 0)
            elif event == "event_msg" and p.get("type") == "token_count":
                info = p.get("info") or {}
                cumulative = (info.get("total_token_usage") or {}).get("total_tokens")
                u = info.get("last_token_usage") or {}
                if cumulative is not None and u.get("total_tokens") is not None:
                    key = f"legacy/{stamp}/{cumulative}/{u['total_tokens']}"
                    legacy.setdefault(cumulative, (key, stamp, model or "Codex", u["total_tokens"], u.get("cached_input_tokens", 0)))
        elif kind == "Claude" and event == "assistant":
            msg = row.get("message") or {}
            u = msg.get("usage") or {}
            key = msg.get("id") or row.get("requestId")
            if key:
                cache = u.get("cache_read_input_tokens", 0)
                total = cache + sum(u.get(k, 0) for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens"))
                yield "claude/" + key, stamp, msg.get("model"), total, cache
        elif kind == "DeepSeek":
            data = row.get("data") or {}
            if event == "request/context":
                model = data.get("model", model)
            elif event == "assistant/message":
                u = data.get("usage") or {}
                key = (data.get("message") or {}).get("id") or f"{path.parent.name}/{row.get('seq', '')}"
                yield "dsh/" + key, row.get("time"), model, u.get("totalTokens"), u.get("cacheReadTokens", 0)
    for cumulative, item in legacy.items():
        if cumulative not in explicit:
            yield item


def database_events(path, since, until):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        query = """SELECT id, time_created, json_extract(data,'$.modelID'), json_extract(data,'$.tokens')
                   FROM message WHERE time_created >= ? AND time_created < ? AND json_valid(data)
                   AND json_extract(data,'$.role')='assistant'"""
        for key, stamp, model, raw in db.execute(query, (since, until)):
            u = json.loads(raw or "{}") or {}
            cache = u.get("cache") or {}
            total = u.get("total")
            if total is None:
                total = sum(u.get(k, 0) for k in ("input", "output", "reasoning")) + cache.get("read", 0) + cache.get("write", 0)
            yield "message/" + key, stamp, model, total, cache.get("read", 0)


def open_history(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=8)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS usage_event(id BLOB PRIMARY KEY, day TEXT NOT NULL,
            model TEXT NOT NULL, total INTEGER NOT NULL, cache_read INTEGER NOT NULL) WITHOUT ROWID;
        CREATE INDEX IF NOT EXISTS usage_day ON usage_event(day,model);
        CREATE TABLE IF NOT EXISTS scanned(path BLOB PRIMARY KEY, stamp INTEGER, size INTEGER);
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
    """)
    return db


def sync(path, home=None, env=None, today=None):
    home = home or Path.home()
    env = os.environ if env is None else env
    today = today or date.today()
    errors = set()
    codex = Path(env.get("CODEX_HOME") or home / ".codex")
    claude = Path(env.get("CLAUDE_CONFIG_DIR") or home / ".claude")
    grok = Path(env.get("GROK_HOME") or home / ".grok")
    sources = [(codex / folder, "rollout-*.jsonl*", "Codex") for folder in ("sessions", "archived_sessions")]
    sources += [(claude / "projects", "*.jsonl", "Claude"), (home / ".dsh/sessions", "session.*.jsonl*", "DeepSeek"),
                (grok / "sessions", "usage.json", "Grok")]
    with closing(open_history(path)) as db:
        mark = db.execute("SELECT value FROM settings WHERE key='since'").fetchone()
        since = min(date.fromisoformat(mark[0]), today) if mark else today - timedelta(days=29)
        first = db.execute("SELECT value FROM settings WHERE key='first_day'").fetchone()
        first_day = date.fromisoformat(first[0]) if first else since
        with db:
            db.execute("INSERT OR IGNORE INTO settings VALUES('first_day',?)", (first_day.isoformat(),))

        def midnight(day):
            return int(datetime.combine(day, datetime.min.time()).timestamp() * 1000)

        def save(events, earliest):
            for key, raw, model, total, cache in events:
                if not model or not isinstance(total, int) or not isinstance(cache, int) or not 0 <= cache <= total or total <= 0:
                    continue
                try:
                    day = local_date(raw)
                except (ValueError, OverflowError, OSError):
                    continue
                if day and earliest <= day <= today:
                    db.execute("""INSERT INTO usage_event VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                        model=excluded.model,total=excluded.total,cache_read=excluded.cache_read
                        WHERE (excluded.total,excluded.cache_read) > (usage_event.total,usage_event.cache_read)""",
                               (hashlib.sha256(key.encode()).digest(), day.isoformat(), model, total, cache))
        start_ms = midnight(since)
        first_ms = midnight(first_day)
        for root, pattern, kind in sources:
            try:
                for file in root.rglob(pattern):
                    if file.suffix not in (".json", ".jsonl", ".zst", ".zstd"):
                        continue
                    try:
                        st = file.stat()
                        if st.st_mtime * 1000 < first_ms:
                            continue
                        file_id = hashlib.sha256(os.path.normcase(str(file)).encode()).digest()
                        signature = (st.st_mtime_ns, st.st_size)
                        if db.execute("SELECT stamp,size FROM scanned WHERE path=?", (file_id,)).fetchone() == signature:
                            continue
                        with db:
                            save(log_events(file, kind), first_day)
                            db.execute("INSERT OR REPLACE INTO scanned VALUES(?,?,?)", (file_id, *signature))
                    except (ValueError, OSError, TypeError, AttributeError, EOFError, zstd.ZstdError):
                        errors.add(kind)
            except OSError:
                errors.add(kind)
        data = Path(env.get("XDG_DATA_HOME") or home / ".local/share")
        for client in ("opencode", "mimocode"):
            file = data / client / (client + ".db")
            if file.is_file():
                try:
                    with db:
                        save(database_events(file, start_ms, midnight(today + timedelta(days=1))), since)
                except (ValueError, sqlite3.Error, OSError):
                    errors.add(client)
        if not errors:
            with db:
                db.execute("INSERT OR REPLACE INTO settings VALUES('since',?)", (today.isoformat(),))
        return sorted(errors)


def history(path):
    with closing(open_history(path)) as db:
        return db.execute("""SELECT day,model,sum(total),sum(cache_read) FROM usage_event
                             GROUP BY day,model ORDER BY day DESC, sum(total) DESC""").fetchall()


def compact(n):
    for scale, suffix in ((1_000_000, "M"), (1000, "K")):
        if n >= scale:
            return f"{n / scale:.2f}".rstrip("0").rstrip(".") + suffix
    return str(n)
