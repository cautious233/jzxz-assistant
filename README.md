# 建筑学长助手 · JZXZ Assistant

在 Microsoft Edge 里自动关闭建筑学长的活动广告，进入 AI 对话操作页时默认选择 2K。配套的本地 MCP 让 Codex 等 AI 客户端可以按顺序上传参考图、准备草稿、查找历史任务和下载原图。

[Windows x64 一体包](https://github.com/cautious233/jzxz-assistant/releases/latest/download/jzxz-assistant-windows-x64.zip) · [macOS 一体包](https://github.com/cautious233/jzxz-assistant/releases/latest/download/jzxz-assistant-macos.zip) · [Linux 一体包](https://github.com/cautious233/jzxz-assistant/releases/latest/download/jzxz-assistant-linux.zip) · [全部版本与校验值](https://github.com/cautious233/jzxz-assistant/releases)

扩展使用 Manifest V3，面向桌面版 Microsoft Edge。只需要关广告和默认 2K 时，解压后把 `extension` 放在固定目录，在 Edge 扩展页加载即可。需要 AI 读写草稿、查询任务或下载原图时，请安装对应系统的一体包。第三方项目，使用你在建筑学长网站的登录状态和已有权益。

| 平台 | 安装方法 | 验证范围 |
| --- | --- | --- |
| Windows 10/11 x64 | 解压后双击 `install.cmd`，内含 Python 3.13.12，使用系统 .NET Framework 和 curl | v1.4.0 在 Edge 159 验证过本机通信，v1.4.1 待 Windows 实机复测 |
| macOS | 双击 `install.command` 或运行 `python3 install.py` | 已验证安装、MCP 自重载及三张历史原图下载 |
| Linux | 运行 `python3 install.py` | 提供稳定版 Edge 安装路径，待实机验证 |

macOS 和 Linux 需要 Python 3.9+ 及 `/usr/bin/curl`。Windows 请下载 Release 的完整包，GitHub 自动生成的源码压缩包不含 Python 运行环境。

## v1.4.1 更新

- 修复新版成图域名导致的原图下载失败。只有指定 CDN 的 HTTPS 原图才能保存，下载会核对文件格式与像素尺寸。只有下载入口但没有可确认的原图时，返回 `original_unavailable`。
- 自动恢复本机连接，保留迟到的历史查询回执。提交前登记请求号，回执不明时可按原号追查，不会自动重发生成任务。
- 参考图同时校验扩展名、文件头及浏览器解码结果。提示词出现站点标记时，返回标记位置和可复核的灯光措辞建议。未确认的标记会阻止提交。

## 复制这段话给 AI 安装

```text
请安装 https://github.com/cautious233/jzxz-assistant 最新正式版的 Edge 扩展和 MCP。
先检查当前系统、处理器架构、桌面版 Edge 和 AI 客户端。下载同一 Release 的 SHA256SUMS 和对应一体包，Windows x64 选 windows-x64，Mac 选 macos，Linux 选 linux。计算所选 ZIP 的 SHA-256 并与对应文件名的校验值比较。检查并解压安装包，在解压目录执行 Windows 的 .\install.cmd 或 Mac/Linux 的 python3 install.py。遇到旧版同名配置时保留原配置并提示我。
在 edge://extensions 开启开发人员模式，加载安装脚本输出的 extension 目录。如需我确认，请提示我。运行 Windows 的 .\install.cmd --check 或 Mac/Linux 的 python3 install.py --check。如果已有 Codex CLI，再运行 codex mcp get jzxz-assistant。使用其他客户端时按安装器输出接入 stdio。只做只读验收，不上传图片、不提交生成。报告实际版本和连接状态。
```

## 自己安装

1. 完整解压对应的一体包，按上表运行安装程序。脚本会将文件复制到当前用户目录，注册 Edge 本机消息程序。找到 Codex CLI 时会自动执行 `codex mcp add`，否则输出其他客户端可用的 MCP 配置。
2. 打开 `edge://extensions/`，开启「开发人员模式」，选择「加载解压缩的扩展」。使用安装程序显示的目录。Windows 为 `%LOCALAPPDATA%\JZXZ Assistant\extension`，macOS 为 `~/Library/Application Support/JZXZ Assistant/extension`，Linux 默认为 `~/.config/JZXZ Assistant/extension`。
3. 打开[AI 对话操作页](https://www.jzxz.com/ai/banana_modifier/operate)，按需登录。在解压目录运行上面对应系统的 `--check` 命令，确认返回扩展版本、渲染协议和两个开关。重连 AI 客户端。

可选参数 `--no-open` 跳过打开窗口，`--no-codex` 跳过自动注册 Codex。Windows 自带的 Python 运行环境和许可证在 `runtime` 文件夹内。

## 使用示例

点击工具栏的「建筑学长助手」可分别开关自动关广告和默认 2K。活动海报和横幅会持续检测，普通弹窗只在刚进入页面、尚未进行键鼠操作时尝试关闭。智能体首页不会打开画质菜单。操作页会在切换模型时重新应用默认值，能否选择 2K 取决于网站和账号。

生成过程只使用本项目的 MCP 工具，包括故障恢复。禁止使用 Computer Use 或其他外部自动化代操作。连接中断时保留任务号和请求号，先通过 MCP 只读核验。该限制通过服务工具和客户端指令执行，无法关闭客户端另行安装的工具。

可以把下面的任务交给已接入 MCP 的 AI。

> 打开独立的建筑学长草稿，依次上传我指定的机位底图、材质参考和光影参考。选择 Seedream 5.5、16:9、2K、1 张。先列出实际附件顺序、模型、比例、画质、预计消耗和本月剩余次数，等我确认后再提交。

> 找到昨天那张沿河透视，核对原提示词和时间后把原图下载到我指定的新文件，避免触发细节增强。

| MCP 工具 | 用途 |
| --- | --- |
| `check_render_pipeline` | 使用指定的 `tab_id` 只读检查协议、连接及近期任务状态 |
| `reload_extension` | 经明确授权后只重载当前扩展，随后用 `get_settings` 核对版本 |
| `get_settings`、`set_settings` | 读取扩展版本及开关，修改广告和 2K 设置 |
| `open_render_page`、`get_render_state` | 找到操作页，读取当前草稿、附件、额度和草稿令牌 |
| `prepare_render`、`upload_images` | 设置参数与提示词，按顺序向网站上传本地 PNG、JPEG 或 WebP |
| `submit_render` | **会消耗额度**。必须传入 `tab_id`、最新草稿令牌和唯一的 `request_id` |
| `get_render_request` | 按原 `request_id` 查回执。候选任务需复核模型、时间及提示词，禁止换号补发 |
| `list_render_jobs`、`get_render_job` | 查询已加载的历史卡片和任务状态 |
| `download_render` | 按任务 ID 和图片序号下载已有原图，目标为尚不存在的绝对路径 |

多页时可用 `open_render_page(new_tab=true, foreground=true)` 创建前台工作页。多个标签同时工作时请指定 `tab_id`。上传超时后，使用同一标签和同一组文件重试，连接器会回读附件并跳过已确认的文件。无法验证的同名附件需要人工核对。下载时可补充 `job_time` 和 `job_prompt` 精确定位。较早记录需要先在网页载入对应日期。

## 数据和权限

扩展在建筑学长两个域名及其子域名上运行。使用 `storage` 保存设置和提交状态，使用 `nativeMessaging` 与本机 Python 程序通信。安装脚本根据随包提供的扩展公钥生成固定 ID，本机消息配置只允许该 ID。MCP 使用标准输入输出。Windows 通过带随机密钥的本机命名管道通信，macOS 和 Linux 使用当前用户专属的 Unix 套接字。

上传会将所选图片发送给建筑学长。下载只接受指定的建筑学长成图 CDN。连接器在用户专属目录记录文件摘要、附件地址、任务和请求号对应关系、提示词摘要与时间。扩展在会话存储中保存提交回执，可能包含提示词。在扩展本地最多保留 64 个站点标记短词。历史查询的迟到回执在扩展内存保留至多 60 秒，已完成任务的原图地址在同一 MCP 进程按标签和任务号保留至多 120 秒。系统清理临时目录后可能需要按历史任务重新核对。只将 MCP 接入你信任的客户端。

## 更新、迁移和卸载

注册位置为 Windows 的 `HKCU\Software\Microsoft\Edge\NativeMessagingHosts\com.jzxz.assistant`、macOS 的 `~/Library/Application Support/Microsoft Edge/NativeMessagingHosts/com.jzxz.assistant.json` 或 Linux 的 `~/.config/microsoft-edge/NativeMessagingHosts/com.jzxz.assistant.json`。Linux 设置了 XDG_CONFIG_HOME 时使用该目录。

- **更新**时先保存草稿，暂时停用扩展，再执行新版安装脚本，在 Edge 扩展页点「重新加载」，保存草稿后刷新操作页，再重连 MCP。用 `--check` 确认服务和扩展均为 1.4.1、渲染协议为 2。从 1.4.0 升级需先在 Edge 重新加载一次，后续当运行中的版本支持 `reload_extension` 时，可由 MCP 触发自重载。
- **从旧版迁移**时，先完成进行中的任务，备份 `codex mcp get jzxz-assistant` 的配置和对应系统的原注册项。确认要迁移后，停用旧扩展、移走旧注册文件并运行 `codex mcp remove jzxz-assistant`，再按上面步骤安装。旧版开关需重新核对。
- **卸载**时在 Edge 移除扩展，运行 `codex mcp remove jzxz-assistant`，移除对应系统的注册项及安装目录。其他客户端请删除相应配置项。

## 开发与测试

扩展源码在 `extension/`，MCP 和原生消息程序共用 `mcp/assistant.py`。Windows 还使用 `mcp/NativeHost.cs` 转发消息。运行时使用 Python 标准库和系统 curl。开发测试使用 Node.js 20+ 和 Python 3.9+，执行 `npm ci --ignore-scripts` 后运行 `npm test`。测试使用模拟页面和本机临时目录。

在仓库根目录运行 `python3 package_release.py /路径/python-3.13.12-embed-amd64.zip` 构建三个平台的发行包。脚本会校验 [Python 官方嵌入式运行环境](https://www.python.org/ftp/python/3.13.12/python-3.13.12-embed-amd64.zip) 的摘要。
