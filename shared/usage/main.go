package main

import (
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"os"
	"time"
)

func run(mode, path, home string, now time.Time) (*report, error) {
	switch mode {
	case "today":
		path = ":memory:" // CLI inspection never changes the user's history.
	case "sync", "history":
		if path == "" {
			return nil, errors.New("missing database path")
		}
	default:
		return nil, errors.New("unknown operation")
	}
	db, e := openStore(path)
	if e != nil {
		return nil, e
	}
	defer db.Close()
	issues := []string{}
	if mode != "history" {
		issues, e = scan(db, home, now, mode == "today")
		if e != nil {
			return nil, e
		}
	}
	result, e := statistics(db, now)
	if e == nil {
		result.Issues = issues
	}
	return result, e
}
func main() {
	mode := flag.String("mode", "sync", "sync, history, or today")
	path := flag.String("db", "", "SQLite history file")
	home := flag.String("home", "", "client user directory")
	flag.Parse()
	if *home == "" {
		var e error
		*home, e = os.UserHomeDir()
		if e != nil {
			fmt.Fprintln(os.Stderr, "Missing user directory")
			os.Exit(1)
		}
	}
	result, e := run(*mode, *path, *home, time.Now())
	if e != nil {
		fmt.Fprintln(os.Stderr, "Unable to read or update local usage history:", e)
		os.Exit(1)
	}
	if e = json.NewEncoder(os.Stdout).Encode(result); e != nil {
		os.Exit(1)
	}
}
