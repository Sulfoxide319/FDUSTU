# 自动学习工具

这个工具把现有课堂 ASR、配套课件和 DeepSeek API 接到一起。你只需要指定正在看的课时，并提供课件 PDF/TXT/MD，脚本会生成一份可复习的 Markdown 笔记。

## 1. 安装依赖

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## 2. 配置 DeepSeek API Key

当前 DeepSeek Chat Completions 接口使用 `https://api.deepseek.com/chat/completions`，脚本默认模型是 `deepseek-v4-pro`。

```powershell
$env:DEEPSEEK_API_KEY="你的 DeepSeek API Key"
```

可选：换成更快/更便宜的模型。

```powershell
$env:DEEPSEEK_MODEL="deepseek-v4-flash"
```

## 3. 一键学习一节课

按课程序号选择：

```powershell
.\.venv\Scripts\python.exe .\learn_lesson.py `
  --lesson 1 `
  --courseware ".\保险经济学\Chapter1\Chapter1.pdf"
```

按平台 `sub_id` 选择：

```powershell
.\.venv\Scripts\python.exe .\learn_lesson.py `
  --sub-id 561538 `
  --courseware ".\保险经济学\Chapter1\Chapter1.pdf"
```

同时喂课件和习题：

```powershell
.\.venv\Scripts\python.exe .\learn_lesson.py `
  --lesson 1 `
  --courseware ".\保险经济学\Chapter1\Chapter1.pdf" `
  --courseware ".\保险经济学\Chapter1\第1章习题.pdf"
```

输出在：

```text
notes\auto\
```

## 4. 不调用 API，先检查输入

```powershell
.\.venv\Scripts\python.exe .\learn_lesson.py `
  --lesson 1 `
  --courseware ".\保险经济学\Chapter1\Chapter1.pdf" `
  --dry-run
```

## 5. 自定义“什么才关键”

工具默认会把老师明确说重点/考试、课件定义公式模型、课堂反复强调、易混边界、习题和作业线索都当成关键候选。

你可以额外补一句提示：

```powershell
.\.venv\Scripts\python.exe .\learn_lesson.py `
  --lesson 1 `
  --courseware ".\保险经济学\Chapter1\Chapter1.pdf" `
  --key-prompt "请特别关注老师讲到 Arrow、期望效用、状态依存商品时和考试证明题有关的部分。"
```

也可以把提示词写到文件里：

```powershell
.\.venv\Scripts\python.exe .\learn_lesson.py `
  --lesson 1 `
  --courseware ".\保险经济学\Chapter1\Chapter1.pdf" `
  --key-prompt-file ".\prompts\exam_keyness.md"
```

## 6. 文本分块脚本

`text_chunker.py` 可以独立使用。它会按 ASR 时间戳行、段落和稳定字符窗口切分，并保留 chunk id、source、kind、时间范围等元数据。

生成 JSONL：

```powershell
.\.venv\Scripts\python.exe .\text_chunker.py `
  ".\captures\01_561538_2026-03-02第1-3节_asr_timestamp_text.txt" `
  ".\保险经济学\Chapter1\Chapter1.pdf" `
  --output ".\captures\study_chunks.jsonl"
```

生成 Markdown 预览：

```powershell
.\.venv\Scripts\python.exe .\text_chunker.py `
  ".\captures\01_561538_2026-03-02第1-3节_asr_timestamp_text.txt" `
  --format md `
  --output ".\captures\study_chunks.md"
```

主学习工具默认也会分块。常用调参：

```powershell
.\.venv\Scripts\python.exe .\learn_lesson.py `
  --lesson 1 `
  --courseware ".\保险经济学\Chapter1\Chapter1.pdf" `
  --chunk-chars 5000 `
  --overlap-chars 600
```

## 7. 常用参数

- `--lesson 1`：按第 1 课查找 `captures\01_*_asr_timestamp_text.txt`
- `--sub-id 561538`：按平台课时 ID 查找
- `--title 2026-03-02`：按标题片段查找
- `--transcript <path>`：直接指定 ASR 文本
- `--courseware <path>`：指定课件，可重复传多个
- `--focus "期末复习"`：改变学习侧重点
- `--key-prompt "..."`：追加“关键性判断”提示
- `--key-prompt-file <path>`：从文件追加“关键性判断”提示
- `--chunk-chars 6000`：单块目标字符数
- `--overlap-chars 700`：相邻块之间保留的重叠字符数
- `--model deepseek-v4-flash`：覆盖模型
- `--thinking disabled`：关闭 thinking mode，输出更快
- `--max-pdf-pages 20`：只读取 PDF 前 20 页
