# Agent Daily Tools

macOS 桌面常驻面板，集成 AI 工具切换、服务额度和本机 Token 用量。

## 构建和运行

需要 macOS 13 或更新版本，以及 Xcode Command Line Tools。运行 `./build.sh` 构建，双击 `build/Agent Daily Tools.app` 打开。

## 许可证

项目源码采用 [MIT 许可证](LICENSE)。随项目分发的 Zstandard 解压代码采用 [BSD 3-Clause 许可证](Vendor/zstd/LICENSE)。

## 项目结构

- `Sources/App/` 管理窗口、菜单栏、命令行入口和主面板布局。
- `Sources/Features/Launcher/` 负责程序启动、切换和状态。
- `Sources/Features/Quota/` 负责服务卡片、额度查询和密钥配置。
- `Sources/Features/Usage/` 负责本机用量读取和按模型汇总。

新增工具时，在 `Sources/Features/` 下建立功能目录，把界面接入 `Sources/App/DailyToolsPanel.swift`，或把操作接入菜单栏。根目录的构建脚本会自动编译新增的 Swift 源码。

## 发布和在线更新

GitHub Actions 在 PR 和 `main` 上构建支持 Apple Silicon 和 Intel 的测试 DMG，可从运行页面下载。正式版通过 [GitHub Releases](https://github.com/HuaWorks/agent-daily-tools/releases) 分发。把正式版拖到「应用程序」后，菜单栏可手动检查更新，也可开启自动检查。

构建和发布均使用 [HuaWorks 共享工作流](https://github.com/HuaWorks/macos-release-workflows)。`macos-release` 环境保存本应用专用的 Sparkle 密钥。Apple 签名和公证凭据可由组织管理员按仓库授权。

给通过 CI 和安装验证的 `main` 提交打递增版本标签，例如 `v1.0.0`。工作流会生成带公证票据的 DMG、SHA-256 校验文件和签名后的 `appcast.xml`，一起上传到 Release 草稿。审核后将草稿发布为最新稳定版本。
