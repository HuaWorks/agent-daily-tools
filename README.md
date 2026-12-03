# Agent Daily Tools

**A macOS menu bar panel for switching AI coding tools, checking account limits, and seeing today's token usage.**

If you use more than one coding agent, keep your tools and usage in a single floating panel. Open the agent you need, see which account is close to its limit, and check how many tokens you used today.

[简体中文](README.zh-CN.md) · [Build from source](#get-started) · [Report an issue](https://github.com/HuaWorks/agent-daily-tools/issues)

## What it does

- **Switch tools in one click.** Open or focus Claude Code, Codex, DeepSeek Harness, and Cursor. The shortcut row shows which apps are running, with activity indicators where supported.
- **Check quotas and balances.** See Codex and Claude usage limits, Grok usage, DeepSeek balances, and Xiaomi MiMo Token Plan credits. Add, remove, and reorder service cards.
- **See today's local token usage.** View totals by model, including cached reads where the logs provide them. Supported local sources include Codex, Claude Code, DeepSeek Harness, Grok CLI, MiMo Code, and OpenCode.
- **Keep the panel where you need it.** Drag it into place, pin it above other windows, or hide it from the menu bar.

## Get started

Requires **macOS 13 or later** on Apple Silicon or Intel. The interface is currently in Simplified Chinese.

**Build from source** with Xcode Command Line Tools installed. Run `xcode-select --install` first if you need them.

```sh
git clone https://github.com/HuaWorks/agent-daily-tools.git
cd agent-daily-tools
./build.sh
open "build/Agent Daily Tools.app"
```

**Prefer a DMG?** The first signed release is pending. GitHub users can download a test DMG from a successful Actions build. macOS may block these test builds under Gatekeeper. Stable installers and in-app updates will be available through GitHub Releases once the first signed release is published. [Test builds](https://github.com/HuaWorks/agent-daily-tools/actions/workflows/build.yml) · [Releases](https://github.com/HuaWorks/agent-daily-tools/releases)

## Set up your services

| Service | Setup |
| --- | --- |
| Codex and Claude | Sign in to Codex or Claude Code, then refresh the panel. |
| Grok | Install the official Grok CLI and run `grok login`. |
| DeepSeek | Open the card's **…** menu, choose **设置 API Key…**, and enter your DeepSeek API key. |
| Xiaomi MiMo Token Plan | Add the MiMo card from the panel header, then set your Token Plan key in the card's **…** menu. |

The menu bar icon lets you show or hide the panel and refresh its data. Use the card's **…** menu to reorder or remove services you rarely use.

## Data and privacy

The app calculates daily token usage on your Mac from supported clients' local session files and databases. For quota and balance checks, it uses your existing sign-in credentials or API key to query the relevant provider. API keys entered in the app are stored in your macOS Keychain. The usage figures describe records available on this Mac.

## Contribute

Bug reports, usability feedback, and pull requests are welcome. For a bug, include your macOS version, the affected tool, and what you expected to happen. Redact account details, API keys, and session contents from logs or screenshots. [Open an issue](https://github.com/HuaWorks/agent-daily-tools/issues/new)

App and menu bar code live in `Sources/App/`. Launcher, quota, and token usage code live in `Sources/Features/`. Build with `./build.sh` and check the changed behavior in the panel before submitting a PR. [Maintainer release guide (中文)](docs/releasing.md)

## License

MIT for the project source. The bundled Zstandard decompression code is distributed under BSD 3-Clause. [MIT license](LICENSE) · [Zstandard license](Vendor/zstd/LICENSE)
