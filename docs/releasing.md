# 发布和在线更新

GitHub Actions 在 PR 和 `main` 上构建支持 Apple Silicon 和 Intel 的测试 DMG，可从运行页面下载。正式版通过 [GitHub Releases](https://github.com/HuaWorks/agent-daily-tools/releases) 分发。把正式版拖到「应用程序」后，菜单栏可手动检查更新，也可开启自动检查。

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

使用 Sparkle 的 `generate_keys` 生成本项目专用的密钥对，并安全备份私钥。给已经通过 CI 并实际安装验证的 `main` 提交打递增版本标签，例如 `v1.0.0`。推送标签后，发布流程会签名、公证、附加公证票据，并将 DMG、SHA-256 校验文件和签名后的 `appcast.xml` 一起上传到 Release 草稿。验证草稿后，将其发布为最新稳定版本。应用通过最新稳定版本的 appcast 检查更新。
