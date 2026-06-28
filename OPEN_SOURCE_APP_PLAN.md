# 开源应用规划：自动课程学习助手

## 1. 产品定位

目标是把当前“保险经济学”项目沉淀成一个可开源、可本地运行、可接入不同 LLM API 的课程学习工具。

用户只需要告诉工具：

- 我正在看哪一节课
- 课堂转写/字幕在哪里
- 配套课件、习题或阅读材料在哪里
- 什么内容对我来说算“关键”

工具自动输出：

- 本节课结构化学习笔记
- 课堂 ASR 与课件之间的对应关系
- 老师强调与考试线索
- 自测题和答案解析
- 可溯源 chunk id、时间戳和文件来源

## 2. 开源边界

应该开源：

- 文本分块、PDF 抽取、课件解析、ASR 导入
- LLM provider 抽象层
- Prompt 模板和用户自定义关键性标准
- CLI、Web UI、本地数据目录规范
- 输出格式和 metadata schema
- 示例数据和测试夹具，使用脱敏/公开材料

不应该直接开源：

- 个人浏览器 profile、cookie、登录状态
- 学校平台私有接口凭证
- 未授权课程视频、课件原文、完整课堂 ASR
- 用户 API key、生成历史中的敏感内容

当前仓库里 `browser-profile/`、`.venv/`、`captures/`、`notes/` 都应该加入 `.gitignore`，只保留少量脱敏 sample。

## 3. 目标用户

- 学生：用自己的课程材料自动生成复习笔记和题目。
- 助教：整理课堂重点、生成复习提纲。
- 自学者：把视频字幕、PDF、阅读材料合成学习路径。
- 开发者：接入其他学校平台、其他模型、其他文档格式。

## 4. MVP 范围

MVP 只做本地工具，不先做复杂云端服务。

必须有：

- CLI：`learn_lesson.py`
- 文本分块：`text_chunker.py`
- LLM provider：DeepSeek OpenAI-compatible API
- 用户可配置关键性提示词：`--key-prompt` / `--key-prompt-file`
- 输入：ASR TXT、PDF/TXT/MD/CSV 课件
- 输出：Markdown note + `.meta.json`
- dry run：不调用 API 也能查看 prompt
- 基础测试：分块、课时匹配、prompt 构造、dry run 输出

暂缓：

- 自动登录抓课
- 自动下载课件
- 多轮增量学习记忆
- Web UI
- 向量数据库/RAG
- 多用户同步

## 5. 推荐架构

```text
course-study-assistant/
  course_study/
    __init__.py
    chunking.py
    documents.py
    lessons.py
    prompts.py
    providers/
      __init__.py
      base.py
      deepseek.py
      openai_compatible.py
    pipeline.py
    outputs.py
  cli/
    learn_lesson.py
    chunk_text.py
  prompts/
    default_note.md
    default_keyness.md
    exam_review.md
  examples/
    sample_transcript.txt
    sample_courseware.md
  tests/
    test_chunking.py
    test_lessons.py
    test_prompts.py
  docs/
    quickstart.md
    configuration.md
    privacy.md
    providers.md
```

当前脚本可以先逐步迁移，不需要一次性重构。

## 6. 核心数据模型

### Lesson

- `lesson_no`
- `sub_id`
- `title`
- `transcript_path`
- `courseware_paths`

### TextChunk

- `chunk_id`
- `source`
- `kind`
- `index`
- `text`
- `char_count`
- `start_time`
- `end_time`

### StudyRun

- `run_id`
- `lesson`
- `provider`
- `model`
- `focus`
- `keyness_prompt`
- `chunk_config`
- `input_files`
- `output_note`
- `created_at`

### StudyNote

- Markdown body
- generated metadata
- source citations by chunk id
- optional structured JSON sections later

## 7. LLM Provider 设计

先实现 OpenAI-compatible provider：

- `base_url`
- `api_key_env`
- `model`
- `extra_payload`
- `supports_thinking`

DeepSeek provider 是它的一个配置：

- `base_url=https://api.deepseek.com`
- `api_key_env=DEEPSEEK_API_KEY`
- 默认模型：`deepseek-v4-pro`
- 可选模型：`deepseek-v4-flash`

后续可加：

- OpenAI
- SiliconFlow
- Moonshot/Kimi
- Qwen
- 本地 Ollama

## 8. Prompt 设计

Prompt 分三层：

- 系统角色：严谨学习助手，只基于材料作答。
- 输出模板：笔记结构、题目结构、引用要求。
- 关键性标准：默认标准 + 用户额外标准。

关键性标准要可组合：

```text
默认关键性标准
+ 课程类型配置，比如“期末复习”
+ 用户本次运行补充，比如“特别关注证明题”
+ 未来 UI 中的勾选项，比如“更多自测题”
```

## 9. 输出设计

Markdown 是默认人类可读输出。

同时保留 `.meta.json`，用于：

- 复现实验
- 调试 prompt
- UI 展示来源
- 后续索引和搜索

后续可以增加结构化 JSON：

- `summary`
- `concepts`
- `exam_focus`
- `questions`
- `citations`

## 10. 隐私与合规

开源 README 必须明确：

- 工具不会内置绕过登录或破解 DRM 的功能。
- 用户只应处理自己有权访问和使用的材料。
- 默认不上传任何文件，只有调用 LLM API 时会把选定文本发送给 provider。
- API key 只从环境变量读取，不写入日志和输出文件。
- 建议提供 `--dry-run` 让用户检查发送内容。
- `.gitignore` 默认排除本地材料和输出。

## 11. 开发路线图

### Phase 0：整理当前仓库

- 新增 `.gitignore`
- 把工具文档整理成 `docs/`
- 提供 sample 而不是提交真实课程材料
- 给脚本加基础测试

### Phase 1：稳定 CLI MVP

- 完善 `text_chunker.py`
- 完善 `learn_lesson.py`
- 提供 provider 配置
- 支持 prompt 文件
- 输出 `.meta.json`
- 加 `--dry-run`
- 加 `--list-lessons`

### Phase 2：包结构化

- 建立 `course_study/` 包
- 把脚本逻辑迁移到模块
- CLI 只保留参数解析
- 加 pytest
- 加 GitHub Actions

### Phase 3：可用应用

- 做一个本地 Web UI
- 上传/选择 ASR 和课件
- 选择模型、关键性标准、输出模板
- 展示生成进度和笔记
- 支持历史记录

### Phase 4：扩展生态

- 插件式 provider
- 插件式课程平台导入器
- 多语言课程支持
- Anki/Obsidian/Notion 导出
- 向量检索和跨课复习

## 12. 建议 issue 拆分

- `chore: add gitignore for local materials and generated outputs`
- `feat: add text chunking module and CLI`
- `feat: add configurable keyness prompts`
- `feat: add DeepSeek provider abstraction`
- `feat: add lesson listing command`
- `test: cover transcript matching and chunking`
- `docs: write quickstart and privacy policy`
- `refactor: move scripts into course_study package`
- `feat: add local web UI MVP`
- `feat: export notes to Obsidian-compatible vault`

## 13. 下一步优先级

最值得马上做的三件事：

1. 加 `.gitignore`，避免把本地资料和浏览器状态推到公开仓库。
2. 给 `text_chunker.py` 和 `learn_lesson.py --dry-run` 写测试。
3. 把 provider 调用抽象出来，避免 DeepSeek 逻辑粘在 pipeline 里。

