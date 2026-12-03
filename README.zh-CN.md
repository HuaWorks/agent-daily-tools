# Agent Daily Tools

**在一个 macOS 菜单栏面板里，切换 AI 编程工具、查看账号额度和今日 Token 用量。**

如果你每天在多个 AI 编程工具间切换，可以把常用工具和使用情况放在同一个悬浮面板里。需要时一键切换，看一眼哪个账号快到额度上限，也能随时了解今天用了多少 Token。

[English](README.md) · [从源码构建](#开始使用) · [反馈问题](https://github.com/HuaWorks/agent-daily-tools/issues)

## 主要功能

- **一键切换工具。** 打开或切换到 Claude Code、Codex、DeepSeek Harness 和 Cursor。快捷栏显示哪些应用正在运行，并在支持的工具上显示活动状态。
- **查看额度和余额。** 集中查看 Codex 和 Claude 使用额度、Grok 用量、DeepSeek 余额以及小米 MiMo Token Plan 积分。服务卡片可以添加、移除和排序。
- **查看本机今日 Token。** 按模型汇总 Token 用量，记录中有缓存读取数据时会一并显示。支持读取 Codex、Claude Code、DeepSeek Harness、Grok CLI、MiMo Code 和 OpenCode 的本机记录。
- **把面板放在顺手的位置。** 拖动面板，按需置顶，也可以从菜单栏隐藏。

## 开始使用

支持运行 **macOS 13 或更新版本**的 Apple Silicon 和 Intel Mac。

**从源码构建**需要 Xcode Command Line Tools。尚未安装时，先运行 `xcode-select --install`。

```sh
git clone https://github.com/HuaWorks/agent-daily-tools.git
cd agent-daily-tools
./build.sh
open "build/Agent Daily Tools.app"
```

**想直接下载 DMG？** 首个签名正式版尚未发布。登录 GitHub 后，可以从成功的 Actions 构建下载测试 DMG，测试包可能被 macOS Gatekeeper 拦截。首个签名正式版发布后，可从 GitHub Releases 安装并通过应用内菜单接收更新。[测试构建](https://github.com/HuaWorks/agent-daily-tools/actions/workflows/build.yml) · [正式版本](https://github.com/HuaWorks/agent-daily-tools/releases)

## 配置你使用的服务

| 服务 | 配置方式 |
| --- | --- |
| Codex 和 Claude | 在 Codex 或 Claude Code 登录，再刷新面板。 |
| Grok | 安装官方 Grok CLI 并运行 `grok login`。 |
| DeepSeek | 打开卡片的 **…** 菜单，选择 **设置 API Key…**，输入 DeepSeek API Key。 |
| 小米 MiMo Token Plan | 从面板顶部添加 MiMo 卡片，再通过卡片的 **…** 菜单设置 Token Plan 密钥。 |

菜单栏图标可以显示或隐藏面板，也可以立即刷新。用卡片的 **…** 菜单调整顺序或移除不常用的服务。

## 数据与隐私

今日 Token 用量基于受支持工具的本机会话文件和数据库在 Mac 上计算。查询额度或余额时，应用使用现有登录凭据或 API Key 请求对应服务。你在面板中输入的 API Key 保存在 macOS 钥匙串。今日用量反映的是这台 Mac 上可读到的记录。

## 参与贡献

欢迎反馈问题、提出功能建议或提交 PR。报错时请附上 macOS 版本、受影响的工具和预期行为。提供日志或截图前，请遮盖账号信息、API Key 和会话内容。[提交 Issue](https://github.com/HuaWorks/agent-daily-tools/issues/new)

应用和菜单栏代码在 `Sources/App/`，工具切换、额度和 Token 用量功能在 `Sources/Features/`。提交 PR 前运行 `./build.sh`，并在面板中验证改动。[维护者发布指南](docs/releasing.md)

## 许可证

项目源码采用 MIT 许可证。随项目分发的 Zstandard 解压代码采用 BSD 3-Clause 许可证。[MIT 许可证](LICENSE) · [Zstandard 许可证](Vendor/zstd/LICENSE)
