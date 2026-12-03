package main

import (
	"crypto/sha256"
	"database/sql"
	"encoding/json"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
	"time"

	"github.com/klauspost/compress/zstd"
)

func fixtureHome(t *testing.T) string {
	t.Helper()
	for _, key := range []string{"CODEX_HOME", "CLAUDE_CONFIG_DIR", "GROK_HOME", "XDG_DATA_HOME"} {
		t.Setenv(key, "")
	}
	return t.TempDir()
}
func writeFile(t *testing.T, path string, data []byte) {
	t.Helper()
	if e := os.MkdirAll(filepath.Dir(path), 0700); e != nil {
		t.Fatal(e)
	}
	if e := os.WriteFile(path, data, 0600); e != nil {
		t.Fatal(e)
	}
}
func sqlExec(t *testing.T, db *sql.DB, sql string, args ...any) {
	t.Helper()
	if _, e := db.Exec(sql, args...); e != nil {
		t.Fatal(e)
	}
}
func syncTest(t *testing.T, path, home string, now time.Time) *report {
	t.Helper()
	r, e := run("sync", path, home, now)
	if e != nil {
		t.Fatal(e)
	}
	return r
}
func TestNativeSources(t *testing.T) {
	home := fixtureHome(t)
	path := filepath.Join(home, "db", "usage.sqlite3")
	now := time.Now()
	stamp := midnight(now).Format(time.RFC3339)
	lines := func(text string) []byte { return []byte(strings.ReplaceAll(text, "STAMP", stamp)) }
	codex := lines(`{"type":"turn_context","payload":{"model":"gpt-test"}}
{"type":"event_msg","timestamp":"STAMP","payload":{"type":"token_count","info":{"total_token_usage":{"total_tokens":8},"last_token_usage":{"total_tokens":8}}}}
{"type":"token_usage_record","timestamp":"STAMP","payload":{"thread_token_usage":{"total_tokens":8},"response_id":"r","usage":{"total_tokens":8,"cached_input_tokens":3}}}
{"type":"event_msg","timestamp":"STAMP","payload":{"type":"token_count","info":{"total_token_usage":{"total_tokens":12},"last_token_usage":{"total_tokens":4}}}}`)
	encoder, e := zstd.NewWriter(nil)
	if e != nil {
		t.Fatal(e)
	}
	defer encoder.Close()
	writeFile(t, filepath.Join(home, ".codex/sessions/rollout-1.jsonl.zst"), encoder.EncodeAll(codex, nil))
	writeFile(t, filepath.Join(home, ".codex/archived_sessions/rollout-replay.jsonl"), codex)
	writeFile(t, filepath.Join(home, ".claude/projects/p/session.jsonl"), lines(`{"type":"assistant","timestamp":"STAMP","message":{"id":"msg","model":"deepseek-flash","usage":{"input_tokens":2,"output_tokens":4,"cache_creation_input_tokens":1,"cache_read_input_tokens":7}}}`))
	harness := lines(`{"type":"request/context","data":{"model":"deepseek-flash"}}
{"type":"assistant/message","seq":2,"time":"STAMP","data":{"usage":{"totalTokens":6,"cacheReadTokens":3}}}`)
	writeFile(t, filepath.Join(home, ".dsh/sessions/p/session.v4.jsonl.zstd"), encoder.EncodeAll(harness, nil))
	writeFile(t, filepath.Join(home, ".grok/sessions/s/usage.json"), lines(`{"sessionId":"s","turns":[{"turn":1,"endedAt":"STAMP","totalTokens":5,"modelUsage":{"grok-a":{"totalTokens":2},"grok-b":{"totalTokens":3}}},{"turn":2,"endedAt":"STAMP","totalTokens":10,"cachedInputTokens":4}]}`))
	for _, client := range []string{"opencode", "mimocode"} {
		dir := filepath.Join(home, ".local", "share", client)
		if e := os.MkdirAll(dir, 0700); e != nil {
			t.Fatal(e)
		}
		db, e := sql.Open("sqlite", filepath.Join(dir, client+".db"))
		if e != nil {
			t.Fatal(e)
		}
		sqlExec(t, db, "CREATE TABLE message(id TEXT,time_created INTEGER,data TEXT)")
		sqlExec(t, db, "INSERT INTO message VALUES(?,?,?)", "shared", midnight(now).UnixMilli(), `{"role":"assistant","modelID":"mimo-test","tokens":{"input":1,"output":2,"reasoning":3,"cache":{"read":4,"write":5}}}`)
		db.Close()
	}
	r := syncTest(t, path, home, now)
	if len(r.Issues) != 0 {
		t.Fatal(r.Issues)
	}
	totals := r.Periods["all"].Summary
	for key, want := range map[string]int64{"all": 62, "Codex": 12, "DeepSeek": 20, "Grok": 15, "MiMo": 15} {
		if totals[key] == nil || totals[key].Total != want {
			t.Errorf("%s: got %+v, want %d", key, totals[key], want)
		}
	}
	if totals["all"].Cache != 21 {
		t.Fatalf("cached %d", totals["all"].Cache)
	}
	again := syncTest(t, path, home, now)
	if !reflect.DeepEqual(r, again) {
		t.Fatal("duplicate refresh changed report")
	}
	broken := filepath.Join(home, ".codex/sessions/rollout-bad.jsonl.zst")
	writeFile(t, broken, []byte("broken archive"))
	partial := syncTest(t, path, home, now)
	if !reflect.DeepEqual(partial.Issues, []string{"Codex"}) || partial.Periods["all"].Summary["all"].Total != 62 {
		t.Fatal("failed source discarded history")
	}
}
func TestUpgradeAndPeriods(t *testing.T) {
	for _, platform := range []string{"macOS", "Windows"} {
		t.Run(platform, func(t *testing.T) {
			home := fixtureHome(t)
			path := filepath.Join(home, "old.sqlite3")
			now := time.Now()
			db, e := sql.Open("sqlite", path)
			if e != nil {
				t.Fatal(e)
			}
			sqlExec(t, db, `CREATE TABLE usage_event(id BLOB PRIMARY KEY,day TEXT NOT NULL,model TEXT NOT NULL,total INTEGER NOT NULL,cache_read INTEGER NOT NULL) WITHOUT ROWID`)
			today := midnight(now)
			before := today.AddDate(0, 0, -45)
			old := before.AddDate(0, 0, -1)
			key := sha256.Sum256([]byte("claude/previous"))
			sqlExec(t, db, "INSERT INTO usage_event VALUES(?,?,?,?,?)", key[:], old.Format(time.DateOnly), "claude-original", 100, 40)
			if platform == "macOS" {
				sqlExec(t, db, "CREATE TABLE import_state(id INTEGER PRIMARY KEY CHECK(id=1),closed_before INTEGER NOT NULL)")
				sqlExec(t, db, "INSERT INTO import_state VALUES(1,?)", before.Unix())
			} else {
				sqlExec(t, db, "CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT)")
				sqlExec(t, db, "INSERT INTO settings VALUES('since',?),('first_day',?)", before.Format(time.DateOnly), old.Format(time.DateOnly))
				sqlExec(t, db, "CREATE TABLE scanned(path BLOB PRIMARY KEY,stamp INTEGER,size INTEGER)")
			}
			db.Close()
			file := filepath.Join(home, ".claude/projects/p/changes.jsonl")
			var rows []string
			appendMsg := func(id string, day time.Time, n int) {
				data, e := json.Marshal(object{"timestamp": day.Format(time.RFC3339), "type": "assistant", "message": object{
					"id": id, "model": "claude-original", "usage": object{"input_tokens": n}}})
				if e != nil {
					t.Fatal(e)
				}
				rows = append(rows, string(data))
			}
			appendMsg("previous", old, 100)
			appendMsg("gap", before, 10)
			appendMsg("month", today.AddDate(0, 0, -29), 20)
			appendMsg("week", today.AddDate(0, 0, -6), 30)
			appendMsg("today", today, 15)
			writeFile(t, file, []byte(strings.Join(rows, "\n")))
			r := syncTest(t, path, home, now)
			check := func(r *report, period string, want int64) {
				t.Helper()
				if r.Periods[period].Summary["all"].Total != want {
					t.Fatalf("%s total, wanted %d", period, want)
				}
			}
			check(r, "all", 175)
			check(r, "month", 65)
			check(r, "week", 45)
			appendMsg("today", today, 22)
			writeFile(t, file, []byte(strings.Join(rows, "\n")))
			r = syncTest(t, path, home, now)
			check(r, "all", 182)
			if r.Days[r.Today]["Claude"].Total != 22 {
				t.Fatal("partial revision duplicated")
			}
			if e := os.Remove(file); e != nil {
				t.Fatal(e)
			}
			tomorrow := syncTest(t, path, home, today.AddDate(0, 0, 1))
			check(tomorrow, "all", 182)
			check(tomorrow, "week", 22)
			cached, e := run("history", path, home, today.AddDate(0, 0, 1))
			if e != nil || !reflect.DeepEqual(cached, tomorrow) {
				t.Fatal("reopening with missing logs changed history")
			}
		})
	}
}
