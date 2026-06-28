# 本地 Web 前端

第一版 Web 应用由 FastAPI 后端和 React/Vite 前端组成。后端复用现有 ASR、分块、DeepSeek 调用逻辑；前端提供课时选择、课件多选、关键提示词、Dry Run、生成任务和历史笔记预览。

## 安装依赖

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
cd .\frontend
npm install
npm run build
cd ..
```

## 启动

```powershell
.\.venv\Scripts\python.exe .\web_app.py
```

打开：

```text
http://127.0.0.1:8766
```

如果要调用 DeepSeek 生成正式笔记，先设置：

```powershell
$env:DEEPSEEK_API_KEY="你的 DeepSeek API Key"
```

没有 API key 时，界面仍可使用 `Dry Run` 和 `分块预览`。

## 开发模式

后端：

```powershell
.\.venv\Scripts\python.exe .\web_app.py
```

前端：

```powershell
cd .\frontend
npm run dev
```

开发地址：

```text
http://127.0.0.1:5173
```

Vite 会把 `/api` 请求代理到 `http://127.0.0.1:8766`。

## 已实现 API

- `GET /api/health`
- `GET /api/lessons`
- `GET /api/files/courseware`
- `POST /api/chunks/preview`
- `POST /api/study-runs/dry-run`
- `POST /api/study-runs`
- `GET /api/study-runs/{run_id}`
- `GET /api/notes`
- `GET /api/notes/{note_id}`

