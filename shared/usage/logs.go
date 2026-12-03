// Native client formats. Event keys must stay compatible with both pre-core databases.
package main

import (
	"bufio"
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"

	"github.com/klauspost/compress/zstd"
)

type object = map[string]any

func obj(v any) object { o, _ := v.(map[string]any); return o }
func str(v any) string { s, _ := v.(string); return s }
func number(v any) (int64, bool) {
	n, ok := v.(json.Number)
	if !ok {
		return 0, false
	}
	i, e := n.Int64()
	return i, e == nil
}
func count(v any) int64 { n, _ := number(v); return n }
func first(values ...string) string {
	for _, s := range values {
		if s != "" {
			return s
		}
	}
	return ""
}
func ident(v any) string {
	switch x := v.(type) {
	case string:
		return x
	case json.Number:
		return x.String()
	}
	return ""
}
func decode(r io.Reader, v any) error { d := json.NewDecoder(r); d.UseNumber(); return d.Decode(v) }

func timestamp(value any) (time.Time, bool) {
	if n, ok := value.(json.Number); ok {
		f, e := n.Float64()
		if e != nil {
			return time.Time{}, false
		}
		if f > 100_000_000_000 {
			f /= 1000
		}
		sec := int64(f)
		return time.Unix(sec, int64((f-float64(sec))*1e9)), true
	}
	s := str(value)
	for _, layout := range []string{time.RFC3339Nano, "2006-01-02T15:04:05", "2006-01-02 15:04:05"} {
		t, e := time.ParseInLocation(layout, s, time.Local)
		if e == nil {
			return t, true
		}
	}
	return time.Time{}, false
}

type event struct {
	day, model   string
	total, cache int64
}
type batch struct {
	events     map[string]event
	since, now time.Time
	retry      bool
}

func newBatch(since, now time.Time) *batch {
	return &batch{events: map[string]event{}, since: since, now: now}
}
func (b *batch) add(key string, raw any, model string, total, cache int64) {
	if key == "" || model == "" || total <= 0 || cache < 0 || cache > total {
		return
	}
	t, ok := timestamp(raw)
	if !ok || t.Before(b.since) {
		return
	}
	if t.After(b.now) {
		b.retry = true
		return
	}
	old := b.events[key]
	if old.total > total || (old.total == total && old.cache >= cache) {
		return
	}
	b.events[key] = event{t.In(time.Local).Format(time.DateOnly), model, total, cache}
}

type legacyEvent struct {
	key, model, stamp string
	total, cache      int64
}

func parseLog(path, kind string, b *batch) error {
	f, e := os.Open(path)
	if e != nil {
		return e
	}
	defer f.Close()
	if kind == "Grok" {
		return parseGrok(f, filepath.Base(filepath.Dir(path)), b)
	}
	var reader io.Reader = f
	if ext := filepath.Ext(path); ext == ".zst" || ext == ".zstd" {
		z, e := zstd.NewReader(f, zstd.WithDecoderConcurrency(1))
		if e != nil {
			return e
		}
		defer z.Close()
		reader = z
	}
	session := strings.Split(filepath.Base(path), ".jsonl")[0]
	model := ""
	explicit := map[int64]bool{}
	legacy := map[int64]legacyEvent{}
	readCodex := func(row object) {
		stamp, typ := row["timestamp"], str(row["type"])
		p := obj(row["payload"])
		switch typ {
		case "session_meta":
			session = first(str(p["id"]), session)
			model = first(str(p["model"]), model)
		case "turn_context":
			model = first(str(p["model"]), model)
		case "token_usage_record":
			u := obj(p["usage"])
			total, valid := number(u["total_tokens"])
			if !valid {
				break
			}
			sum, ok := number(obj(p["thread_token_usage"])["total_tokens"])
			if ok {
				explicit[sum] = true
			} else {
				sum = total
			}
			id := first(str(p["response_id"]), fmt.Sprintf("%s/%d/%s", session, sum, str(stamp)))
			b.add("codex/"+id, stamp, first(str(p["model"]), model, "Codex"), total, count(u["cached_input_tokens"]))
		case "event_msg":
			if str(p["type"]) != "token_count" {
				break
			}
			info := obj(p["info"])
			sum, ok := number(obj(info["total_token_usage"])["total_tokens"])
			u := obj(info["last_token_usage"])
			total, valid := number(u["total_tokens"])
			if _, seen := legacy[sum]; ok && valid && !seen {
				legacy[sum] = legacyEvent{fmt.Sprintf("legacy/%s/%d/%d", str(stamp), sum, total), first(model, "Codex"), str(stamp), total, count(u["cached_input_tokens"])}
			}
		}
	}
	err := visitRecords(reader, kind, func(row object) {
		switch kind {
		case "Codex":
			readCodex(row)
		case "Claude":
			readClaude(row, b)
		case "DeepSeek":
			data := obj(row["data"])
			switch str(row["type"]) {
			case "request/context":
				model = first(str(data["model"]), model)
			case "assistant/message":
				id := first(str(obj(data["message"])["id"]), filepath.Base(filepath.Dir(path))+"/"+ident(row["seq"]))
				u := obj(data["usage"])
				b.add("dsh/"+id, row["time"], model, count(u["totalTokens"]), count(u["cacheReadTokens"]))
			}
		}
	})
	if err != nil {
		if err != io.ErrUnexpectedEOF {
			return err
		}
		b.retry = true // complete records from the last open frame are still usable
	}

	for sum, r := range legacy {
		if !explicit[sum] {
			b.add(r.key, r.stamp, r.model, r.total, r.cache)
		}
	}
	return nil
}

func readClaude(row object, b *batch) {
	if str(row["type"]) != "assistant" {
		return
	}
	m := obj(row["message"])
	id := first(str(m["id"]), str(row["requestId"]))
	if id == "" {
		return
	}
	u := obj(m["usage"])
	cache := count(u["cache_read_input_tokens"])
	total := cache + count(u["input_tokens"]) + count(u["output_tokens"]) + count(u["cache_creation_input_tokens"])
	b.add("claude/"+id, row["timestamp"], str(m["model"]), total, cache)
}

func visitRecords(r io.Reader, kind string, visit func(object)) error {
	// ReadBytes has no Scanner token-size limit. Discard unrelated lines before JSON decoding.
	lines := bufio.NewReaderSize(r, 65536)
	for {
		line, err := lines.ReadBytes('\n')
		if relevant(kind, line) {
			var row object
			if decode(bytes.NewReader(line), &row) == nil {
				visit(row)
			}
		}
		if err == io.EOF {
			return nil
		}
		if err != nil {
			return err
		}
	}
}

var markers = map[string][]string{
	"Codex":    {`"session_meta"`, `"turn_context"`, `"token_usage_record"`, `"token_count"`},
	"Claude":   {`"usage"`},
	"DeepSeek": {`"request/context"`, `"assistant/message"`},
}

func relevant(kind string, line []byte) bool {
	for _, s := range markers[kind] {
		if bytes.Contains(line, []byte(s)) {
			return true
		}
	}
	return false
}

func parseGrok(r io.Reader, fallback string, b *batch) error {
	var root object
	if e := decode(r, &root); e != nil {
		return e
	}
	turns, _ := root["turns"].([]any)
	for index, item := range turns {
		t := obj(item)
		stamp := t["endedAt"]
		total, ok := number(t["totalTokens"])
		if !ok {
			continue
		}
		id := "grok/" + first(str(root["sessionId"]), fallback) + "/" + first(ident(t["turn"]), strconv.Itoa(index))
		models := obj(t["modelUsage"])
		valid := len(models) > 0
		var sum int64
		for _, m := range models {
			n, ok := number(obj(m)["totalTokens"])
			if !ok || n < 0 {
				valid = false
			}
			sum += n
		}
		if valid && sum == total {
			for name, m := range models {
				b.add(id+"/"+name, stamp, name, count(obj(m)["totalTokens"]), 0)
			}
		} else {
			model := "Grok"
			if len(models) == 1 {
				for name := range models {
					model = name
				}
			} else if len(models) == 0 {
				model = first(str(t["primaryModelId"]), model)
			}
			b.add(id, stamp, model, total, count(t["cachedInputTokens"]))
		}
	}
	return nil
}
