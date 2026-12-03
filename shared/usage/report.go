package main

import (
	"database/sql"
	"sort"
	"strings"
	"time"
)

func service(model string) string {
	parts := strings.Split(strings.Trim(model, "/"), "/")
	name := strings.ToLower(parts[len(parts)-1])
	switch {
	case strings.HasPrefix(name, "deepseek"):
		return "DeepSeek"
	case strings.HasPrefix(name, "claude"):
		return "Claude"
	case strings.HasPrefix(name, "grok") || strings.HasPrefix(name, "cursor-grok-"):
		return "Grok"
	case strings.HasPrefix(name, "mimo"):
		return "MiMo"
	case strings.HasPrefix(name, "gpt-") || strings.HasPrefix(name, "codex"):
		return "Codex"
	}
	switch strings.Split(name, "-")[0] {
	case "o1", "o3", "o4":
		return "Codex"
	}
	if len(parts) > 1 {
		switch strings.ToLower(parts[len(parts)-2]) {
		case "openai":
			return "Codex"
		case "anthropic":
			return "Claude"
		case "deepseek":
			return "DeepSeek"
		}
	}
	return "其他"
}

type modelUsage struct {
	Model string `json:"model"`
	Total int64  `json:"total"`
	Cache int64  `json:"cacheRead"`
}
type bucket struct {
	Total  int64        `json:"total"`
	Cache  int64        `json:"cacheRead"`
	Models []modelUsage `json:"models"`
	index  map[string]int
}
type byService map[string]*bucket

func (g byService) add(m modelUsage) {
	for _, s := range []string{"all", service(m.Model)} {
		b := g[s]
		if b == nil {
			b = &bucket{index: map[string]int{}}
			g[s] = b
		}
		b.Total += m.Total
		b.Cache += m.Cache
		if i, ok := b.index[m.Model]; ok {
			b.Models[i].Total += m.Total
			b.Models[i].Cache += m.Cache
		} else {
			b.index[m.Model] = len(b.Models)
			b.Models = append(b.Models, m)
		}
	}
}
func (g byService) finish() {
	for _, b := range g {
		sort.Slice(b.Models, func(i, j int) bool {
			a, c := b.Models[i], b.Models[j]
			if a.Total == c.Total {
				return a.Model < c.Model
			}
			return a.Total > c.Total
		})
		b.index = nil
	}
}

type period struct {
	Start   string    `json:"start"`
	Summary byService `json:"summary"`
}
type report struct {
	Today   string               `json:"today"`
	Days    map[string]byService `json:"days"`
	Periods map[string]*period   `json:"periods"`
	Issues  []string             `json:"issues"`
}

func statistics(db *sql.DB, now time.Time) (*report, error) {
	today := now.Format(time.DateOnly)
	r := &report{Today: today, Days: map[string]byService{}, Issues: []string{}, Periods: map[string]*period{
		"week":  {now.AddDate(0, 0, -6).Format(time.DateOnly), byService{}},
		"month": {now.AddDate(0, 0, -29).Format(time.DateOnly), byService{}},
		"all":   {today, byService{}},
	}}
	rows, e := db.Query("SELECT day,model,sum(total),sum(cache_read) FROM usage_event WHERE day<=? GROUP BY day,model", today)
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	for rows.Next() {
		var day string
		var m modelUsage
		if e := rows.Scan(&day, &m.Model, &m.Total, &m.Cache); e != nil {
			return nil, e
		}
		if r.Days[day] == nil {
			r.Days[day] = byService{}
		}
		r.Days[day].add(m)
		if day < r.Periods["all"].Start {
			r.Periods["all"].Start = day
		}
		for _, p := range r.Periods {
			if day >= p.Start {
				p.Summary.add(m)
			}
		}
	}
	for _, d := range r.Days {
		d.finish()
	}
	for _, p := range r.Periods {
		p.Summary.finish()
	}
	return r, rows.Err()
}
