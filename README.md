# Agent Daily Tools

**A desktop panel for macOS and Windows for switching AI coding tools, checking account limits, and seeing today's token usage.**

If you use more than one coding agent, keep your tools and usage in a single floating panel. Open the agent you need, see which account is close to its limit, and check how many tokens you used today.

[简体中文](README.zh-CN.md) · [macOS](#macos) · [Windows](#windows) · [Report an issue](https://github.com/HuaWorks/agent-daily-tools/issues)

| Platform | Package | Launcher status |
| --- | --- | --- |
| macOS 13+, Apple Silicon and Intel | Universal DMG | Shows running apps and session activity where supported |
| Windows 10/11 x64 (preview) | Setup EXE or portable ZIP | Highlights tools with open windows |

Both editions run independently of CC Switch and store usage history locally in SQLite. The interface is in Simplified Chinese.

## What it does

- **Switch tools in one click.** Open or focus Claude Code, Codex, DeepSeek Harness, Cursor, Antigravity, and ZCode. The shortcut row shows which apps are running, with activity indicators where supported.
- **Check quotas and balances.** See Codex and Claude usage limits, Grok usage, Antigravity model quotas, DeepSeek balances, and Xiaomi MiMo Token Plan credits. Add, remove, and reorder service cards.
- **See today's local token usage.** View totals by model, including cached reads where the logs provide them. Supported local sources include Codex, Claude Code, DeepSeek Harness, Grok CLI, MiMo Code, and OpenCode.
- **Explore usage history.** Open the statistics window to see daily tokens over the last 7 days, 30 days, or all time. Filter by service or click a day for model totals. History is stored locally in SQLite, starting with available records from the past 30 days.
- **Keep the panel where you need it.** Drag the floating panel into place. Reopen it from the macOS menu bar or the Windows system tray.

## Windows

For in-app updates, install the Windows x64 **Setup.exe** from a stable Release. It installs for the current user. The tray menu offers **检查更新…** and an **自动检查更新** toggle. When you accept an update, WinSparkle verifies the installer signature and Inno Setup upgrades and restarts the panel. To move from the portable edition, exit it from its tray before installing. The installer and portable edition use the same settings and SQLite history.

On Windows 10/11 x64, extract the entire Windows x64 portable ZIP and double-click `Agent Daily Tools.exe`. Click a tool to open or focus its native Windows window, or right-click to select its executable. Closing the panel keeps it in the system tray. Use **统计** to explore local token history. The SQLite database lives in `%LOCALAPPDATA%\Agent Daily Tools\usage.sqlite3`.

Codex and Claude use CLI sign-in files, Grok uses the installed CLI, and DeepSeek and MiMo read the `DEEPSEEK_API_KEY` and `MIMO_API_KEY` environment variables. For Antigravity, install the official CLI and sign in with `agy`. If the card is hidden, add it with **＋**. Add the MiMo and Zhipu cards with **＋** when needed. The launcher highlights detected windows. This edition reads native Windows client data. With Go (version in `shared/usage/go.mod`) and Python 3.9+ installed, run `python windows/package.py` to build the portable zip. The Windows CI workflow smoke-tests the packaged executable.

## macOS

Requires **macOS 13 or later** on Apple Silicon or Intel.

**Build from source** with Xcode Command Line Tools, Python 3.9+, and the Go toolchain specified in `shared/usage/go.mod` installed. Run `xcode-select --install` first if you need them.

```sh
git clone https://github.com/HuaWorks/agent-daily-tools.git
cd agent-daily-tools
./build.sh
open "build/Agent Daily Tools.app"
```

**Prefer a DMG?** The first signed release is pending. GitHub users can download a test DMG from a successful Actions build. macOS may block these test builds under Gatekeeper. Stable installers and in-app updates will be available through GitHub Releases once the first signed release is published. [Test builds](https://github.com/HuaWorks/agent-daily-tools/actions/workflows/build.yml) · [Releases](https://github.com/HuaWorks/agent-daily-tools/releases)

## Set up your services on macOS

| Service | Setup |
| --- | --- |
| Codex and Claude | Sign in to Codex or Claude Code, then refresh the panel. |
| Zhipu GLM Coding Plan | Add the card from the panel header. Use a mainland China personal Coding Plan API key. Reuse Claude Code settings pointing to the official mainland China endpoint, or set `ZHIPU_API_KEY`. On macOS you can also enter a key from the card’s **…** menu. |
| Antigravity | Install the official CLI and sign in with `agy`. The card shows remaining quota and reset times, refreshes every 5 minutes, and supports **立即查询额度** from its **…** menu. |
| Grok | Install the official Grok CLI and run `grok login`. |
| DeepSeek | Open the card's **…** menu, choose **设置 API Key…**, and enter your DeepSeek API key. |
| Xiaomi MiMo Token Plan | Add the MiMo card from the panel header, then set your Token Plan key in the card's **…** menu. |

The menu bar icon lets you show or hide the panel and refresh its data. Use the card's **…** menu to reorder or remove services you rarely use.

## Data and privacy

The app calculates daily token usage on your computer from supported clients' local session files and databases. For quota and balance checks, it uses your existing sign-in credentials or API key to query the relevant provider. On macOS, API keys entered in the panel are stored in Keychain. The Windows edition reads API keys from environment variables.

## Contribute

Bug reports, usability feedback, and pull requests are welcome. For a bug, include your operating system and version, the affected tool, and what you expected to happen. Redact account details, API keys, and session contents from logs or screenshots. [Open an issue](https://github.com/HuaWorks/agent-daily-tools/issues/new)

Both applications ship a native helper built from `shared/usage/`. Change client log parsing in `logs.go`, database imports and deduplication in `store.go`, and model attribution and period summaries in `report.go`. Run `go test ./...` from that directory. Users receive the helper inside the application package. The macOS interface is in `Sources/` and the Windows interface is in `windows/`. [Maintainer release guide (中文)](docs/releasing.md)

## License

The application source uses the MIT license. Both packages include third-party notices for the usage helper. The Windows ZIP also includes notices for its Python runtime, wxPython, NumPy, and distlib launcher. [MIT license](LICENSE)
