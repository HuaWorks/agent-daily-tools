# 发布和在线更新

每个 PR 和推送到 `main` 的提交会分别构建 macOS 通用 DMG 和 Windows x64 便携 ZIP。Windows 工作流先测试用量统计，再从解压后的 exe 打开面板和统计窗口。可从各工作流的运行页面下载对应产物。

推送稳定版本标签时，发布流程会复用同一 Windows 工作流。通过测试的 ZIP 和 macOS 公证 DMG 使用同一版本号，随各自的 SHA-256 文件上传到同一份 GitHub Release 草稿。Windows 预览版通过解压新版 ZIP 更新，历史数据保存在用户目录。Sparkle 更新源用于 macOS。

首次发版前，在 GitHub 仓库的 `macos-release` 环境配置以下内容，并将该环境限制为受信任的发布标签。

| 类型 | 名称 | 内容 |
| --- | --- | --- |
| Secret | `MACOS_CERTIFICATE_BASE64` | Developer ID Application 身份的密码保护 PKCS#12 文件，经 Base64 编码 |
| Secret | `MACOS_CERTIFICATE_PASSWORD` | PKCS#12 导出密码 |
| Secret | `APPLE_ID` | 提交公证的 Apple 账户 |
| Secret | `APPLE_TEAM_ID` | Developer ID 所属 Team ID |
| Secret | `APPLE_APP_SPECIFIC_PASSWORD` | Apple 账户的 App 专用密码 |
| Secret | `SPARKLE_PRIVATE_KEY` | 本项目专用的 Sparkle EdDSA 私钥 |
| Variable | `SPARKLE_PUBLIC_KEY` | 与私钥配对的 Sparkle 公钥 |

使用 Sparkle 的 `generate_keys` 生成本项目专用的密钥对，并安全备份私钥。给已经通过 CI 并实际安装验证的 `main` 提交打递增版本标签，例如 `v1.0.0`。推送标签后，发布流程会签名、公证、附加公证票据，并将签名后的 `appcast.xml` 加入草稿。发布前在 macOS 上检查安装和更新，在 Windows 上解压 ZIP，检查托盘及已安装工具的窗口切换。
