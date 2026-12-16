# 建筑学长助手 · JZXZ Assistant

在 Microsoft Edge 里自动关闭建筑学长的活动广告，进入 AI 对话操作页时默认选择 2K。配套的本地 MCP 让 Codex 等 AI 客户端可以按顺序上传参考图、准备草稿、查找历史任务和下载原图。

**[下载一体包](https://github.com/cautious233/jzxz-assistant/releases/latest/download/jzxz-assistant-macos.zip)** · [版本记录](https://github.com/cautious233/jzxz-assistant/releases) · [反馈问题](https://github.com/cautious233/jzxz-assistant/issues)

完整安装适用于 **macOS + Microsoft Edge + Python 3.9 或更新版本**。默认安装脚本需要能在终端运行 `codex`。仅使用浏览器功能时，可直接加载压缩包里的 `extension` 文件夹。这是第三方项目，使用你在建筑学长网站上的登录状态和已有权益。

## 复制这段话给 AI 安装

把下面整段交给能操作本机终端的 AI。安装过程无需管理员权限。首次加载扩展时，Edge 需要你在扩展页确认文件夹。

```text
请在我的 Mac 上安装 https://github.com/cautious233/jzxz-assistant 的最新正式版，包括 Edge 扩展和本地 MCP。
先检查 Edge、Python 3.9+ 和 Codex CLI。下载同一 Release 的 jzxz-assistant-macos.zip 与 SHA256SUMS，用 shasum -a 256 -c SHA256SUMS 验证后解压。检查安装脚本，在解压目录执行 python3 install.py。若检测到旧版或同名配置，先告诉我冲突位置，保留原配置。
在 edge://extensions 开启开发人员模式，加载 ~/Library/Application Support/JZXZ Assistant/extension。如果需要我在 Edge 确认，请明确提示。安装后运行 python3 install.py --check，再检查 codex mcp get jzxz-assistant。只做只读验收，不上传图片、不提交生成、不消耗额度。报告实际版本、连接状态及未完成步骤。
```

## 自己安装

1. 下载并解压一体包，在解压目录运行 `python3 install.py`，也可双击 `install.command`。脚本将文件复制到用户资料库，在 Edge 注册本机消息程序，并执行 `codex mcp add jzxz-assistant`。
2. 打开 `edge://extensions/`，开启「开发人员模式」，选择「加载解压缩的扩展」。在文件选择器按 ⌘⇧G，粘贴 `~/Library/Application Support/JZXZ Assistant/extension`。**选择安装后的目录**，以后可以移走下载包。
3. 打开[AI 对话操作页](https://www.jzxz.com/ai/banana_modifier/operate)，按需登录。在解压目录运行以下只读检查，再让客户端重新连接 MCP。

```sh
python3 install.py --check
codex mcp get jzxz-assistant
```

第一条应显示版本、渲染协议和两个开关。第二条应显示已启用的 stdio 服务。其他 MCP 客户端请运行 `python3 install.py --no-codex`，将脚本输出的 `mcpServers` 条目合并到客户端配置。使用 `--no-open` 可以跳过打开 Finder 和 Edge。

## 使用示例

点击工具栏的「建筑学长助手」可分别开关自动关广告和默认 2K。活动海报和横幅会持续检测，普通弹窗只在刚进入页面、尚未进行键鼠操作时尝试关闭。智能体首页不会打开画质菜单。操作页会在切换模型时重新应用默认值，能否选择 2K 取决于网站和账号。

可以把下面的任务交给已接入 MCP 的 AI。

> 打开独立的建筑学长草稿，依次上传我指定的机位底图、材质参考和光影参考。选择 Seedream 5.5、16:9、2K、1 张。先列出实际附件顺序、模型、比例、画质、预计消耗和本月剩余次数，等我确认后再提交。

> 找到昨天那张沿河透视，核对原提示词和时间后把原图下载到我指定的新文件，避免触发细节增强。

| MCP 工具 | 用途 |
| --- | --- |
| `get_settings`、`set_settings` | 读取扩展版本及开关，修改广告和 2K 设置 |
| `open_render_page`、`get_render_state` | 找到操作页，读取当前草稿、附件、额度和草稿令牌 |
| `prepare_render`、`upload_images` | 设置参数与提示词，按顺序向网站上传本地 PNG、JPEG 或 WebP |
| `submit_render` | **会消耗额度**。使用最新草稿令牌和唯一请求 ID，重试同一提交时沿用该 ID |
| `list_render_jobs`、`get_render_job` | 查询已加载的历史卡片和任务状态 |
| `download_render` | 按任务 ID 和图片序号下载已有原图，目标为尚不存在的绝对路径 |

多个标签同时工作时请指定 `tab_id`。上传超时后，使用同一标签和同一组文件重试，连接器会回读附件并跳过已确认的文件。无法验证的同名附件需要人工核对。下载时可补充 `job_time` 和 `job_prompt` 精确定位。较早记录需要先在网页载入对应日期。

## 数据和权限

扩展在建筑学长两个域名及其子域名上运行。使用 `storage` 保存设置和提交状态，使用 `nativeMessaging` 与本机 Python 程序通信。安装脚本根据随包提供的扩展公钥生成固定 ID，本机消息配置只允许该 ID。MCP 通过标准输入输出和本机 Unix 套接字连接。当前 macOS 用户下的程序可访问该套接字。

上传会将所选图片发送给建筑学长。下载只接受指定的建筑学长成图 CDN。连接器在用户专属临时目录保存文件摘要、附件地址、任务标签、提示词和时间，系统清理临时目录后可能需要重新定位。只将 MCP 接入你信任的客户端。

## 更新、迁移和卸载

- **更新**时重新执行新版安装脚本，在 Edge 扩展页点「重新加载」，保存草稿后刷新操作页，再重连 MCP。
- **从旧版迁移**时，先完成进行中的任务，备份 `codex mcp get jzxz-assistant` 的配置和 `~/Library/Application Support/Microsoft Edge/NativeMessagingHosts/com.jzxz.assistant.json`。确认要迁移后，停用旧扩展、移走旧注册文件并运行 `codex mcp remove jzxz-assistant`，再按上面步骤安装。旧版开关需重新核对。
- **卸载**时在 Edge 移除扩展，运行 `codex mcp remove jzxz-assistant`，移除上述本机消息注册文件和 `~/Library/Application Support/JZXZ Assistant`。其他客户端请删除相应配置项。

## 开发与测试

扩展源码在 `extension/`，MCP 和原生消息程序共用 `mcp/assistant.py`。运行时仅使用 Python 标准库和系统 curl。开发测试使用 Node.js 20+ 和 Python 3.9+，执行 `npm ci --ignore-scripts` 后运行 `npm test`。测试使用模拟页面和本机临时目录。
