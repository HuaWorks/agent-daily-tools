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
