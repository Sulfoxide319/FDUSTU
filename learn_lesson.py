from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from text_chunker import build_keyness_prompt, chunk_text, extract_file_text, format_chunks_for_prompt


CAPTURES_DIR = Path("captures")
NOTES_DIR = Path("notes")
DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-v4-pro"


@dataclass(frozen=True)
class TranscriptSource:
    path: Path
    sub_id: str
    lesson_no: str
    title: str


def safe_label(value: str, max_len: int = 72) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", value)
    cleaned = re.sub(r"\s+", "_", cleaned).strip("._")
    return (cleaned[:max_len].strip("._") or "lesson")


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def parse_transcript_name(path: Path) -> TranscriptSource:
    name = path.name
    match = re.match(r"(?P<lesson>\d+)_(?P<sub_id>\d+)_(?P<title>.+?)(?:_asr_timestamp_text)?\.txt$", name)
    if match:
        return TranscriptSource(
            path=path,
            sub_id=match.group("sub_id"),
            lesson_no=match.group("lesson"),
            title=match.group("title"),
        )
    return TranscriptSource(path=path, sub_id="unknown", lesson_no="", title=path.stem)


def find_transcript(args: argparse.Namespace) -> TranscriptSource:
    if args.transcript:
        path = args.transcript.resolve()
        if not path.exists():
            raise FileNotFoundError(f"transcript not found: {path}")
        return parse_transcript_name(path)

    candidates = [parse_transcript_name(path) for path in sorted(CAPTURES_DIR.glob("*_asr_timestamp_text.txt"))]
    if args.sub_id:
        candidates = [item for item in candidates if item.sub_id == str(args.sub_id)]
    if args.lesson:
        lesson = str(args.lesson).zfill(2) if str(args.lesson).isdigit() else str(args.lesson)
        candidates = [
            item
            for item in candidates
            if item.lesson_no == lesson or item.lesson_no.lstrip("0") == str(args.lesson).lstrip("0")
        ]
    if args.title:
        candidates = [item for item in candidates if args.title.lower() in item.title.lower()]

    if not candidates:
        selector = ", ".join(
            part
            for part in [
                f"lesson={args.lesson}" if args.lesson else "",
                f"sub_id={args.sub_id}" if args.sub_id else "",
                f"title={args.title}" if args.title else "",
            ]
            if part
        )
        raise FileNotFoundError(f"no transcript matched {selector or 'the given selector'}")
    if len(candidates) > 1 and not (args.lesson or args.sub_id or args.title):
        raise ValueError("multiple transcripts found; pass --lesson, --sub-id, --title, or --transcript")
    return candidates[0]


def extract_courseware(paths: list[Path], max_pdf_pages: int | None) -> str:
    chunks = []
    for path in paths:
        resolved = path.resolve()
        if not resolved.exists():
            raise FileNotFoundError(f"courseware not found: {resolved}")
        content = extract_file_text(resolved, max_pdf_pages)
        chunks.append(f"# {resolved.name}\n\n{content}")
    return "\n\n".join(chunks)


def chunk_courseware_files(args: argparse.Namespace) -> list[Any]:
    chunks = []
    remaining_chars = args.max_courseware_chars
    for path in args.courseware:
        resolved = path.resolve()
        if not resolved.exists():
            raise FileNotFoundError(f"courseware not found: {resolved}")
        content = f"# {resolved.name}\n\n{extract_file_text(resolved, args.max_pdf_pages)}"
        if remaining_chars <= 0:
            break
        content = trim_block(f"配套课件 {resolved.name}", content, min(len(content), remaining_chars))
        remaining_chars -= len(content)
        chunks.extend(
            chunk_text(
                content,
                source=resolved.name,
                kind="courseware",
                chunk_chars=args.chunk_chars,
                overlap_chars=args.overlap_chars,
                min_chunk_chars=args.min_chunk_chars,
            )
        )
    return chunks


def trim_block(label: str, text: str, limit: int) -> str:
    normalized = text.strip()
    if len(normalized) <= limit:
        return normalized
    head = normalized[: int(limit * 0.72)]
    tail = normalized[-int(limit * 0.28) :]
    return f"{head}\n\n[{label}中间部分因长度限制省略]\n\n{tail}"


def build_prompt(
    transcript: TranscriptSource,
    transcript_chunks: str,
    courseware_chunks: str,
    focus: str,
    keyness_prompt: str,
) -> list[dict[str, str]]:
    system = (
        "你是一名严谨的保险经济学学习助手。你的任务是把课堂转写和课件整合成可复习的学习笔记。"
        "只根据给定材料作答；如果材料不足，要明确写“材料不足”。不要编造老师没有讲过或课件没有出现的内容。"
    )
    user = f"""
我正在学习这一节课，请基于课堂 ASR 和配套课件生成学习材料。

课程信息：
- lesson_no: {transcript.lesson_no or "unknown"}
- sub_id: {transcript.sub_id}
- title: {transcript.title}
- 学习侧重点：{focus}

【什么算“关键”】
{keyness_prompt}

输出为 Markdown，必须包含：
1. 本节一句话
2. 知识框架
3. 核心概念与公式/模型
4. 老师强调或可能考试的地方，并引用 ASR 时间戳线索和 chunk id
5. 易混点
6. 课件与课堂之间的对应关系，并尽量标明 source/chunk
7. 复习清单
8. 自测题：单选 5 道、多选 3 道、判断 5 道、简答/证明 3 道，并附答案与解析
9. 下一步学习建议

【分块后的课堂 ASR】
{transcript_chunks}

【分块后的配套课件】
{courseware_chunks}
""".strip()
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def call_deepseek(
    messages: list[dict[str, str]],
    api_key: str,
    model: str,
    max_tokens: int,
    temperature: float,
    thinking: str,
    timeout: int,
) -> str:
    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "stream": False,
        "max_tokens": max_tokens,
    }
    if model in {"deepseek-v4-flash", "deepseek-v4-pro"}:
        payload["thinking"] = {"type": thinking}
        if thinking == "enabled":
            payload["reasoning_effort"] = "high"
    if thinking == "disabled":
        payload["temperature"] = temperature

    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = Request(
        f"{DEEPSEEK_BASE_URL}/chat/completions",
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"DeepSeek API error {exc.code}: {detail}") from exc

    try:
        return str(data["choices"][0]["message"]["content"]).strip()
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError(f"Unexpected DeepSeek response: {json.dumps(data, ensure_ascii=False)[:1000]}") from exc


def write_outputs(
    transcript: TranscriptSource,
    note: str,
    args: argparse.Namespace,
    dry_run_payload: dict[str, Any] | None = None,
) -> Path:
    args.output_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    base = safe_label(f"{transcript.lesson_no or 'lesson'}_{transcript.sub_id}_{transcript.title}_{stamp}")
    output_path = args.output_dir / f"{base}.md"
    meta_path = args.output_dir / f"{base}.meta.json"

    header = [
        f"# 自动学习笔记：{transcript.title}",
        "",
        f"- lesson_no: `{transcript.lesson_no or 'unknown'}`",
        f"- sub_id: `{transcript.sub_id}`",
        f"- transcript: `{transcript.path}`",
        f"- generated_at: `{time.strftime('%Y-%m-%d %H:%M:%S')}`",
        f"- model: `{args.model}`",
        "",
    ]
    output_path.write_text("\n".join(header) + note.strip() + "\n", encoding="utf-8")
    meta = {
        "lesson_no": transcript.lesson_no,
        "sub_id": transcript.sub_id,
        "title": transcript.title,
        "transcript": str(transcript.path),
        "courseware": [str(path) for path in args.courseware],
        "model": args.model,
        "focus": args.focus,
        "key_prompt": args.key_prompt,
        "key_prompt_file": str(args.key_prompt_file) if args.key_prompt_file else "",
        "chunk_chars": args.chunk_chars,
        "overlap_chars": args.overlap_chars,
        "min_chunk_chars": args.min_chunk_chars,
        "dry_run": bool(args.dry_run),
        "dry_run_payload": dry_run_payload,
    }
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return output_path


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate an automatic study note from one lesson transcript and its courseware using DeepSeek API."
    )
    selector = parser.add_argument_group("lesson selector")
    selector.add_argument("--lesson", help="Lesson number, e.g. 1 or 01")
    selector.add_argument("--sub-id", help="Platform sub_id")
    selector.add_argument("--title", help="Substring of the transcript title")
    selector.add_argument("--transcript", type=Path, help="Explicit transcript txt path")

    parser.add_argument("--courseware", type=Path, action="append", required=True, help="PDF/TXT/MD courseware path")
    parser.add_argument("--output-dir", type=Path, default=NOTES_DIR / "auto")
    parser.add_argument("--focus", default="期末复习、理解概念、整理考试重点")
    parser.add_argument("--key-prompt", default="", help="Extra guidance for deciding what counts as key material")
    parser.add_argument("--key-prompt-file", type=Path, help="TXT/MD file with extra keyness guidance")
    parser.add_argument("--model", default=os.environ.get("DEEPSEEK_MODEL", DEFAULT_MODEL))
    parser.add_argument("--max-tokens", type=int, default=6000)
    parser.add_argument("--temperature", type=float, default=0.2)
    parser.add_argument("--thinking", choices=["enabled", "disabled"], default="enabled")
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("--max-transcript-chars", type=int, default=28000)
    parser.add_argument("--max-courseware-chars", type=int, default=28000)
    parser.add_argument("--chunk-chars", type=int, default=6000)
    parser.add_argument("--overlap-chars", type=int, default=700)
    parser.add_argument("--min-chunk-chars", type=int, default=1200)
    parser.add_argument("--max-pdf-pages", type=int, default=None)
    parser.add_argument("--dry-run", action="store_true", help="Build inputs and write a prompt preview without API call")
    args = parser.parse_args()

    transcript = find_transcript(args)
    transcript_text = trim_block("课堂 ASR", read_text(transcript.path), args.max_transcript_chars)
    transcript_chunk_items = chunk_text(
        transcript_text,
        source=transcript.path.name,
        kind="transcript",
        chunk_chars=args.chunk_chars,
        overlap_chars=args.overlap_chars,
        min_chunk_chars=args.min_chunk_chars,
    )
    courseware_chunk_items = chunk_courseware_files(args)
    transcript_chunks = format_chunks_for_prompt(transcript_chunk_items, "Transcript Chunks")
    courseware_chunks = format_chunks_for_prompt(courseware_chunk_items, "Courseware Chunks")
    keyness_prompt = build_keyness_prompt(args.key_prompt, args.key_prompt_file)
    messages = build_prompt(transcript, transcript_chunks, courseware_chunks, args.focus, keyness_prompt)

    if args.dry_run:
        preview = "## DeepSeek Prompt Preview\n\n```text\n" + messages[-1]["content"][:6000] + "\n```\n"
        output_path = write_outputs(transcript, preview, args, {"messages": messages})
        print(f"dry_run=1")
        print(f"output={output_path}")
        return 0

    api_key = os.environ.get("DEEPSEEK_API_KEY")
    if not api_key:
        print("DEEPSEEK_API_KEY is not set. Set it first, then run again.", file=sys.stderr)
        return 2

    note = call_deepseek(
        messages=messages,
        api_key=api_key,
        model=args.model,
        max_tokens=args.max_tokens,
        temperature=args.temperature,
        thinking=args.thinking,
        timeout=args.timeout,
    )
    output_path = write_outputs(transcript, note, args)
    print(f"output={output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
