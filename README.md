# 课程字幕/ASR 接口捕获脚本

## 本地 Web 应用快速开始

当前项目已经包含一个本地 Web 课程学习助手：FastAPI 后端 + React/Vite 前端。它可以读取本地 ASR、课件和习题，调用 DeepSeek API 生成学习笔记。

一键安装依赖并构建前端：

```powershell
.\scripts\install.ps1
```

启动应用：

```powershell
.\scripts\start.ps1
```

打开：

```text
http://127.0.0.1:8766
```

如果要正式调用 DeepSeek，请先设置：

```powershell
$env:DEEPSEEK_API_KEY="你的 DeepSeek API Key"
```

没有 API key 时仍可使用 Dry Run 和分块预览。更多说明见 `WEB_APP.md`。

## ASR 捕获脚本

这个脚本使用 Playwright `sync_api` 打开一个持久化 Chromium 浏览器上下文，方便你手动登录复旦课程页面后，观察字幕、ASR、转写、文本和 JSON 等网络响应。

脚本不会绕过认证，不会读取或导出 Cookie，也不会上传任何凭证。登录状态只保存在本机的 `browser-profile` 目录中，供 Chromium 持久化上下文继续使用。

## 安装

在 Windows PowerShell 中进入本目录：

```powershell
cd "C:\Users\Sulfoxide\Documents\保险经济学"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m playwright install chromium
```

如果双击或点开 `Activate.ps1`，Windows 可能会弹出“选择一个应用以打开此 .ps1 文件”。不要从资源管理器里打开它，请在 PowerShell 里输入上面的命令执行。

如果 PowerShell 阻止执行虚拟环境激活脚本，可以先在当前 PowerShell 窗口运行：

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

也可以完全不激活虚拟环境，直接用虚拟环境里的 Python 运行：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe .\capture_course_asr.py
```

## 运行

```powershell
python .\capture_course_asr.py
```

运行后会打开 Chromium，并进入：

```text
https://icourse.fudan.edu.cn/livingroom?course_id=33024&sub_id=561538&tenant_code=222
```

如果页面要求登录，请在打开的浏览器里手动登录。登录完成后，进入课程页面并播放视频或音频内容。

如果想一次性抓取课程目录里的所有课时语音识别结果，运行：

```powershell
.\.venv\Scripts\python.exe .\capture_all_course_asr.py
```

脚本会打开同一个持久化 Chromium。你只需要完成一次登录，它会自动读取课程目录并逐个请求每个课时的 `search-trans-result` 接口。每节课会输出一个：

```text
captures\<序号>_<sub_id>_<课时标题>_asr_timestamp_text.txt
```

总清单会写入：

```text
captures\all_course_asr_manifest.json
```

## 查看结果

脚本会监听所有 response，并自动筛选 URL 或 `content-type` 中包含以下关键词的响应：

```text
asr, subtitle, caption, transcript, speech, recognition, vtt, srt, text, json
```

符合条件的文本、JSON、VTT、SRT 响应会保存到：

```text
captures
```

每个响应通常会生成两个文件：

- `*.json` / `*.txt` / `*.vtt` / `*.srt`：响应正文
- `*.meta.json`：响应 URL、状态码、content-type、捕获时间等元数据

脚本也会监听 WebSocket 的 `frame received` 事件。如果收到的 frame 中包含中文，或包含上述关键词，会追加保存到：

```text
captures\websocket_frames.ndjson
```

脚本还会通过 Chrome DevTools Protocol 监听 WebSocket 帧和关键词相关的网络事件。如果浏览器里确实打开了 `socket.io`，通常会在下面这个文件中看到对应 URL：

```text
captures\network_events.ndjson
```

如果页面左侧的逐句识别/转写列表来自 `socket.io`，脚本会保存所有 `socket.io` 收到的 frame。播放视频一会儿后，可以运行下面的命令尝试从 WebSocket frame 中提取中文文本：

```powershell
.\.venv\Scripts\python.exe .\extract_websocket_text.py
```

提取结果会写入：

```text
captures\websocket_text_candidates.txt
```

如果网络接口或 WebSocket 仍然捕不到，脚本还会每 3 秒抓取一次页面当前可见中文文本，适合捕获左侧已经渲染出来的逐句列表。结果会保存到：

```text
captures\dom_text_latest.txt
captures\dom_text_snapshots.ndjson
```

如果抓到了 `search-trans-result` 接口，可以导出带时间戳的转写文本和 CSV：

```powershell
.\.venv\Scripts\python.exe .\export_transcript.py
```

导出结果：

```text
captures\transcript_export.txt
captures\transcript_export.csv
```

如果只想要“时间戳 + 中文语音识别文本”的纯 TXT：

```powershell
.\.venv\Scripts\python.exe .\export_asr_txt.py
```

输出：

```text
captures\asr_timestamp_text.txt
captures\asr_sub_<sub_id>_timestamp_text.txt
```

其中 `asr_timestamp_text.txt` 是最近一次抓到的结果，可能会随着你切换课程目录而变化。`asr_sub_<sub_id>_timestamp_text.txt` 会按课时页面的 `sub_id` 分开保存，适合区分不同课次。

## 停止

捕获完成后，在运行脚本的 PowerShell 窗口按：

```text
Ctrl+C
```

浏览器会关闭，已经保存的文件会保留在 `captures` 目录中。脚本会在退出前自动查找最新的 `search-trans-result` JSON，并导出：

```text
captures\asr_timestamp_text.txt
captures\asr_sub_<sub_id>_timestamp_text.txt
```
