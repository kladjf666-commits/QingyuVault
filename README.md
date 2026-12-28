<p align="center"><img src="site/icon.svg" width="76" alt="青屿密码库"></p>
<h1 align="center">青屿密码库 · QingyuVault</h1>
<p align="center"><strong>你的密码，由你保管。</strong><br>Windows · Android · macOS</p>
<p align="center"><a href="https://kladjf666-commits.github.io/QingyuVault/"><strong>官方网站 ↗</strong></a>　·　<a href="https://kladjf666-commits.github.io/QingyuVault/#privacy">加密演示</a>　·　<a href="https://kladjf666-commits.github.io/QingyuVault/releases.html">下载与版本记录</a>　·　<a href="https://kladjf666-commits.github.io/QingyuVault/#sync">坚果云教程</a></p>

本地密码管理器，使用 KDBX 4 加密文件保存账号、密码和私密笔记。无需注册，默认离线。

[下载 Windows 便携版](https://github.com/kladjf666-commits/QingyuVault/releases/latest/download/QingyuVault-windows-x64.exe) · [版本与校验文件](https://github.com/kladjf666-commits/QingyuVault/releases) · [使用说明](使用说明.md) · [安全与发布](SECURITY.md)

[下载 Android 版](https://github.com/kladjf666-commits/QingyuVault/releases/download/v1.4.0/QingyuVault-android.apk) · [macOS 预览版](https://github.com/kladjf666-commits/QingyuVault/releases/tag/preview-1.2.0) · [坚果云同步与使用说明](跨平台.md)

![青屿密码库，使用虚构数据展示](docs/current-library.png)

## 桌面端常用功能

- 从记事本导入文本，配对相邻的账号和密码。未识别的行可以手动匹配、转为笔记或批量移除。
- 搜索、收藏、自定义分类、生成密码和回收站。双击条目复制密码，30 秒后尝试清理本次复制的内容。
- 本地匹配平台图标。可主动选择 Apple 或 Google 的图标查询，发送前核对搜索词，支持批量预览。
- KDBX 4 密码库可在 KeePassXC 等兼容客户端打开。跨设备使用时通过自己的同步目录共享加密文件，避免并发改写。
- Windows 便携版在「设置与备份」中提供手动更新和可选的自动更新。应用验签后才会安装更新。
- Windows 和 Android 1.4 支持可选的坚果云 WebDAV 同步（试用）。电脑先上传加密库，手机锁定页选择「从坚果云下载」。建议先用测试库跑完一次双向同步。
- Windows 与 Android 1.4 提供[坚果云后量子同步](跨平台.md#后量子同步)。开启同步后，上传前自动加密为 `.pqc`，只需密码库主密码即可解锁，首次使用另需坚果云授权。请先在两端使用新的测试同步名。
- Windows 1.4 还提供可选的[独立离线备份](使用说明.md#后量子备份)，这种备份单独保管私钥，与自动同步分开使用。

![三种外观](docs/themes.png)

## 使用前请读

新建库使用 AES-256 和 Argon2id。主密码遗失无法找回。请先用测试条目熟悉导入、备份和恢复流程，并始终保留独立加密备份。程序未经独立安全审计。首次下载请在可信设备上核对来源，勿从共享可写目录运行。

## 开发

Windows x64，Python 3.14 和 Go 1.27.5。Go 仅在构建时使用，成品已内置后量子组件。在项目根目录用 PowerShell 执行以下命令。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes --only-binary=:all: -r requirements-windows.txt
go -C pqhelper build -mod=readonly -trimpath -buildvcs=false -o ../build/qingyu-age.exe .
.\.venv\Scripts\python.exe -m unittest -v
.\.venv\Scripts\python.exe check_ui.py
.\.venv\Scripts\python.exe check_icons.py
.\.venv\Scripts\python.exe app.py
.\build.ps1
```

测试仅用虚构数据。图标测试默认离线，可加 `--online` 访问公开示例。构建脚本会运行打包后的自检。工作流在推送主分支和提交 PR 时构建，发布流程见 [SECURITY.md](SECURITY.md)。

## 许可

本项目代码使用 [GPL-3.0-only](LICENSE)。依赖及其许可证见 [THIRD-PARTY.txt](THIRD-PARTY.txt)。第三方名称与图标归各自权利人所有，使用范围请参阅[图标来源](图标来源.txt)。[转盘插画说明](插画说明.md)。

