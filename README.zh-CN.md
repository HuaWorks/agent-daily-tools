# Agent Daily Tools

**在 macOS 和 Windows 桌面上，切换 AI 编程工具、查看账号额度和今日 Token 用量。**

如果你每天在多个 AI 编程工具间切换，可以把常用工具和使用情况放在同一个悬浮面板里。需要时一键切换，看一眼哪个账号快到额度上限，也能随时了解今天用了多少 Token。

[English](README.md) · [macOS](#macos) · [Windows](#windows) · [反馈问题](https://github.com/HuaWorks/agent-daily-tools/issues)

| 平台 | 安装包 | 工具状态 |
| --- | --- | --- |
| macOS 13 及以上，Apple Silicon 和 Intel | 通用 DMG | 支持的工具可显示「待回复」「执行中」 |
| Windows 10/11 x64（预览版） | 安装版 EXE 或便携 ZIP | 已打开的工具窗口会高亮 |

两个版本都独立运行，无需安装 CC Switch。每台电脑的 Token 历史保存在自己的 SQLite 数据库里。

## 主要功能

- **一键切换工具。** 打开或切换到 Claude Code、Codex、DeepSeek Harness、Cursor、Antigravity 和 ZCode。快捷栏显示哪些应用正在运行，并在支持的工具上显示活动状态。
- **查看额度和余额。** 集中查看 Codex 和 Claude 使用额度、Grok 用量、Antigravity 模型额度、DeepSeek 余额以及小米 MiMo Token Plan 积分。服务卡片可以添加、移除和排序。
- **查看本机今日 Token。** 按模型汇总 Token 用量，记录中有缓存读取数据时会一并显示。支持读取 Codex、Claude Code、DeepSeek Harness、Grok CLI、MiMo Code 和 OpenCode 的本机记录。
- **查看用量趋势。** 打开统计窗口，按近 7 天、近 30 天或全部历史查看每日 Token，用服务筛选或点击某一天查看模型明细。用量保存在本机 SQLite 数据库，首次会补录近 30 天内仍可读取的记录。
- **把面板放在顺手的位置。** 可拖动悬浮面板，也可以从 macOS 菜单栏或 Windows 系统托盘重新打开。

## Windows

需要自动更新时，从正式 Release 下载 Windows x64 **Setup.exe**，安装到当前用户。托盘右键可选择**检查更新…**，也可开关**自动检查更新**。确认安装后，WinSparkle 验证安装包签名，Inno Setup 完成升级并重新打开面板。已有便携版的用户先从托盘退出，再安装一次即可沿用原来的设置和 SQLite 历史。

在 Windows 10/11 x64 上，将 Windows x64 便携 ZIP 完整解压到一个文件夹，双击 `Agent Daily Tools.exe`。关闭面板后可从系统托盘重新打开，右键托盘图标可退出。Windows 版适配本机桌面程序和当前 Windows 用户的日志目录，WSL 内的会话需单独处理。

点击工具按钮可切换或启动应用，右键可选择安装的 exe。通过服务卡片的「⋯」调整顺序或移除卡片，通过「＋」添加。MiMo 默认隐藏。Codex 和 Claude 读取 CLI 登录文件，Grok 调用本机 `grok.exe`，DeepSeek 和 MiMo 分别读取环境变量 `DEEPSEEK_API_KEY` 和 `MIMO_API_KEY`。Windows 版通过窗口高亮显示已打开的工具。 Antigravity 需要安装官方 CLI 并运行 `agy` 登录。如果卡片未显示，可点击 **＋** 添加。

点击「统计」可查看每日及各模型的 Token 和缓存读取量。数据库位于 `%LOCALAPPDATA%\Agent Daily Tools\usage.sqlite3`，首次补录近 30 天。维护者安装 Python 3.9+ 和 `shared/usage/go.mod` 指定的 Go 工具链后，可运行 `python windows/package.py` 生成便携包，Windows 构建工作流会从解压后的 exe 测试面板和统计窗口。

## macOS

支持运行 **macOS 13 或更新版本**的 Apple Silicon 和 Intel Mac。

**从源码构建**需要 Xcode Command Line Tools、Python 3.9+ 和 `shared/usage/go.mod` 指定的 Go 工具链。尚未安装时，先运行 `xcode-select --install`。

```sh
git clone https://github.com/HuaWorks/agent-daily-tools.git
cd agent-daily-tools
./build.sh
open "build/Agent Daily Tools.app"
```

**想直接下载 DMG？** 首个签名正式版尚未发布。登录 GitHub 后，可以从成功的 Actions 构建下载测试 DMG，测试包可能被 macOS Gatekeeper 拦截。首个签名正式版发布后，可从 GitHub Releases 安装并通过应用内菜单接收更新。[测试构建](https://github.com/HuaWorks/agent-daily-tools/actions/workflows/build.yml) · [正式版本](https://github.com/HuaWorks/agent-daily-tools/releases)

## 在 macOS 上配置服务

| 服务 | 配置方式 |
| --- | --- |
| Codex 和 Claude | 在 Codex 或 Claude Code 登录，再刷新面板。 |
| 智谱 GLM Coding Plan | 先通过面板顶部的 **＋** 添加卡片，再使用国内个人编程套餐 API Key。可复用 Claude Code 中指向智谱国内官方接口的配置，或设置 `ZHIPU_API_KEY` 环境变量。macOS 也可在卡片 **…** 菜单中手动设置。 |
| Antigravity | 安装官方 CLI 并运行 `agy` 登录。卡片显示剩余额度和重置时间，每 5 分钟自动刷新，也可通过 **…** 菜单立即查询。 |
| Grok | 安装官方 Grok CLI 并运行 `grok login`。 |
| DeepSeek | 打开卡片的 **…** 菜单，选择 **设置 API Key…**，输入 DeepSeek API Key。 |
| 小米 MiMo Token Plan | 从面板顶部添加 MiMo 卡片，再通过卡片的 **…** 菜单设置 Token Plan 密钥。 |

菜单栏图标可以显示或隐藏面板，也可以立即刷新。用卡片的 **…** 菜单调整顺序或移除不常用的服务。

## 数据与隐私

今日 Token 用量基于受支持工具的本机会话文件和数据库在当前电脑上计算。查询额度或余额时，应用使用现有登录凭据或 API Key 请求对应服务。macOS 版将面板中输入的 API Key 保存在钥匙串，Windows 版从环境变量读取密钥。

## 参与贡献

欢迎反馈问题、提出功能建议或提交 PR。报错时请附上操作系统及版本、受影响的工具和预期行为。提供日志或截图前，请遮盖账号信息、API Key 和会话内容。[提交 Issue](https://github.com/HuaWorks/agent-daily-tools/issues/new)

两个客户端都随包携带由 `shared/usage/` 编译的统计程序。修改客户端日志解析用 `logs.go`，修改数据库导入及去重用 `store.go`，修改模型归属及统计区间用 `report.go`。在该目录运行 `go test ./...` 可测试这些规则和旧库升级。macOS 界面在 `Sources/`，Windows 界面在 `windows/`。用户直接安装对应平台的包即可。[维护者发布指南](docs/releasing.md)

## 许可证

应用源码采用 MIT 许可证。两端安装包均包含统计核心的第三方许可证。Windows ZIP 另附 Python 运行时、wxPython、NumPy 和 distlib 启动器的许可证。[MIT 许可证](LICENSE)
