package main

import (
	"crypto/sha256"
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"io/fs"
	"net/url"
	"os"
	"path/filepath"
	"runtime"
	"sort"
	"strings"
	"time"

	_ "modernc.org/sqlite"
)

const schema = `
CREATE TABLE IF NOT EXISTS usage_event(id BLOB PRIMARY KEY, day TEXT NOT NULL, model TEXT NOT NULL,
    total INTEGER NOT NULL, cache_read INTEGER NOT NULL) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS usage_day ON usage_event(day,model);
CREATE TABLE IF NOT EXISTS scanned(path BLOB PRIMARY KEY, stamp INTEGER, size INTEGER);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT);
CREATE TABLE IF NOT EXISTS import_state(id INTEGER PRIMARY KEY CHECK(id=1), closed_before INTEGER NOT NULL);`

func openStore(path string) (*sql.DB, error) {
	if path != ":memory:" {
		if e := os.MkdirAll(filepath.Dir(path), 0700); e != nil {
			return nil, e
		}
	}
	db, e := sql.Open("sqlite", path)
	if e != nil {
		return nil, e
	}
	db.SetMaxOpenConns(1)
	if _, e = db.Exec("PRAGMA busy_timeout=8000;" + schema); e != nil {
		db.Close()
		return nil, e
	}
	return db, nil
}

func save(db *sql.DB, b *batch, fileID []byte, info fs.FileInfo) error {
	tx, e := db.Begin()
	if e != nil {
		return e
	}
	defer tx.Rollback()
	put, e := tx.Prepare(`INSERT INTO usage_event(id,day,model,total,cache_read) VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
        model=excluded.model,total=excluded.total,cache_read=excluded.cache_read
        WHERE (excluded.total,excluded.cache_read) > (usage_event.total,usage_event.cache_read)`)
	if e != nil {
		return e
	}
	defer put.Close()
	for key, r := range b.events {
		id := sha256.Sum256([]byte(key))
		if _, e = put.Exec(id[:], r.day, r.model, r.total, r.cache); e != nil {
			return e
		}
	}
	if fileID != nil && !b.retry {
		_, e = tx.Exec("INSERT OR REPLACE INTO scanned VALUES(?,?,?)", fileID, info.ModTime().UnixNano(), info.Size())
		if e != nil {
			return e
		}
	}
	return tx.Commit()
}

func sourceDir(env, fallback string) string {
	if s := os.Getenv(env); s != "" {
		return s
	}
	return fallback
}

type source struct{ root, pattern, kind string }

func inputs(home string) []source {
	codex := sourceDir("CODEX_HOME", filepath.Join(home, ".codex"))
	claude := sourceDir("CLAUDE_CONFIG_DIR", filepath.Join(home, ".claude"))
	grok := sourceDir("GROK_HOME", filepath.Join(home, ".grok"))
	return []source{
		{filepath.Join(codex, "sessions"), "rollout-*.jsonl*", "Codex"},
		{filepath.Join(codex, "archived_sessions"), "rollout-*.jsonl*", "Codex"},
		{filepath.Join(claude, "projects"), "*.jsonl", "Claude"},
		{filepath.Join(home, ".dsh", "sessions"), "session.*.jsonl*", "DeepSeek"},
		{filepath.Join(grok, "sessions"), "usage.json", "Grok"},
	}
}

func readMessages(path string, b *batch) error {
	abs, e := filepath.Abs(path)
	if e != nil {
		return e
	}
	slash := filepath.ToSlash(abs)
	if !strings.HasPrefix(slash, "/") {
		slash = "/" + slash
	}
	uri := url.URL{Scheme: "file", Path: slash, RawQuery: "mode=ro"}
	db, e := sql.Open("sqlite", uri.String())
	if e != nil {
		return e
	}
	defer db.Close()
	db.SetMaxOpenConns(1)
	if _, e = db.Exec("PRAGMA busy_timeout=1000"); e != nil {
		return e
	}
	rows, e := db.Query(`SELECT id,time_created,json_extract(data,'$.modelID'),json_extract(data,'$.tokens') FROM message
        WHERE time_created BETWEEN ? AND ? AND json_valid(data) AND json_extract(data,'$.role')='assistant'`, b.since.UnixMilli(), b.now.UnixMilli())
	if e != nil {
		return e
	}
	defer rows.Close()
	for rows.Next() {
		var key string
		var stamp int64
		var model, raw sql.NullString
		if e := rows.Scan(&key, &stamp, &model, &raw); e != nil {
			return e
		}
		var u object
		if !model.Valid || !raw.Valid || decode(strings.NewReader(raw.String), &u) != nil {
			continue
		}
		cache := obj(u["cache"])
		read := count(cache["read"])
		total, ok := number(u["total"])
		if !ok {
			total = read + count(cache["write"]) + count(u["input"]) + count(u["output"]) + count(u["reasoning"])
		}
		b.add("message/"+key, json.Number(fmt.Sprint(stamp)), model.String, total, read)
	}
	return rows.Err()
}

func midnight(now time.Time) time.Time {
	return time.Date(now.Year(), now.Month(), now.Day(), 0, 0, 0, 0, now.Location())
}

// Existing Windows installs store ISO days; old macOS installs store a local-midnight epoch.
func importRange(db *sql.DB, today time.Time) (first, since time.Time, err error) {
	since = today.AddDate(0, 0, -29)
	var iso string
	err = db.QueryRow("SELECT value FROM settings WHERE key='since'").Scan(&iso)
	if err == nil {
		since, err = time.ParseInLocation(time.DateOnly, iso, time.Local)
	} else if errors.Is(err, sql.ErrNoRows) {
		var epoch int64
		err = db.QueryRow("SELECT closed_before FROM import_state WHERE id=1").Scan(&epoch)
		if err == nil {
			since = time.Unix(epoch, 0).In(time.Local)
		} else if errors.Is(err, sql.ErrNoRows) {
			err = nil
		}
	}
	if err != nil {
		return
	}
	if since.After(today) {
		since = today
	}
	first = today.AddDate(0, 0, -29)
	if since.Before(first) {
		first = since
	}
	_, err = db.Exec("INSERT OR IGNORE INTO settings VALUES('first_day',?)", first.Format(time.DateOnly))
	if err != nil {
		return
	}
	err = db.QueryRow("SELECT value FROM settings WHERE key='first_day'").Scan(&iso)
	if err == nil {
		first, err = time.ParseInLocation(time.DateOnly, iso, time.Local)
	}
	return
}

func scan(db *sql.DB, home string, now time.Time, todayOnly bool) ([]string, error) {
	today := midnight(now)
	first, since := today, today
	if !todayOnly {
		var e error
		first, since, e = importRange(db, today)
		if e != nil {
			return nil, e
		}
	}
	issues := map[string]bool{}
	for _, src := range inputs(home) {
		e := filepath.WalkDir(src.root, func(path string, d fs.DirEntry, walkErr error) error {
			if walkErr != nil {
				if !errors.Is(walkErr, fs.ErrNotExist) {
					issues[src.kind] = true
				}
				return nil
			}
			if d.IsDir() {
				if path != src.root && strings.HasPrefix(d.Name(), ".") {
					return fs.SkipDir
				}
				return nil
			}
			match, _ := filepath.Match(src.pattern, d.Name())
			if !match {
				return nil
			}
			ext := filepath.Ext(path)
			if ext != ".json" && ext != ".jsonl" && ext != ".zst" && ext != ".zstd" {
				return nil
			}
			st, e := d.Info()
			if e != nil {
				issues[src.kind] = true
				return nil
			}
			if !st.Mode().IsRegular() || st.ModTime().Before(first) {
				return nil
			}
			normalized := path
			if runtime.GOOS == "windows" {
				normalized = strings.ToLower(path)
			}
			digest := sha256.Sum256([]byte(normalized))
			var stamp, size int64
			e = db.QueryRow("SELECT stamp,size FROM scanned WHERE path=?", digest[:]).Scan(&stamp, &size)
			if e == nil && stamp == st.ModTime().UnixNano() && size == st.Size() {
				return nil
			}
			if e != nil && !errors.Is(e, sql.ErrNoRows) {
				return e
			}
			b := newBatch(first, now)
			if e = parseLog(path, src.kind, b); e != nil {
				issues[src.kind] = true
				return nil
			}
			return save(db, b, digest[:], st)
		})
		if e != nil {
			return nil, e
		}
	}
	data := sourceDir("XDG_DATA_HOME", filepath.Join(home, ".local", "share"))
	for _, client := range []string{"opencode", "mimocode"} {
		path := filepath.Join(data, client, client+".db")
		if _, e := os.Stat(path); errors.Is(e, fs.ErrNotExist) {
			continue
		}
		b := newBatch(since, now)
		if e := readMessages(path, b); e != nil {
			issues[client] = true
			continue
		}
		if e := save(db, b, nil, nil); e != nil {
			return nil, e
		}
	}
	if len(issues) == 0 && !todayOnly {
		_, e := db.Exec("INSERT INTO settings VALUES('since',?) ON CONFLICT(key) DO UPDATE SET value=max(value,excluded.value)", today.Format(time.DateOnly))
		if e != nil {
			return nil, e
		}
	}
	result := []string{}
	for name := range issues {
		result = append(result, name)
	}
	sort.Strings(result)
	return result, nil
}
