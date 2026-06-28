from __future__ import annotations

import argparse
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable


TIMESTAMP_LINE = re.compile(r"^\[(?P<begin>\d{1,2}:\d{2}(?::\d{2})?)-(?P<end>\d{1,2}:\d{2}(?::\d{2})?)\]\s*(?P<text>.*)$")

DEFAULT_KEYNESS_PROMPT = """默认关键性判断标准：
- 老师明确说“重点”“重要”“考试”“会考”“要掌握”“要记住”“复习时注意”的内容。
- 课堂反复出现、被追问、被拿来连接前后章节的概念。
- 课件中的定义、命题、公式、模型假设、图表结论、推导步骤。
- 容易出选择/判断题的术语边界、条件、反例和易混点。
- 容易出简答/证明/论述题的机制解释、模型比较、经济学直觉。
- ASR 和课件同时出现，或课堂对课件某页作了展开解释的内容。
- 老师讲到作业、习题、往年考试风格、给分点或答题方式的内容。
"""


@dataclass(frozen=True)
class TextUnit:
    source: str
    kind: str
    text: str
    start_time: str = ""
    end_time: str = ""


@dataclass(frozen=True)
class TextChunk:
    chunk_id: str
    source: str
    kind: str
    index: int
    text: str
    char_count: int
    start_time: str = ""
    end_time: str = ""


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def extract_pdf_text(path: Path, max_pages: int | None = None) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise RuntimeError("PDF extraction requires pypdf. Install it with: pip install -r requirements.txt") from exc

    reader = PdfReader(str(path))
    pages = reader.pages[:max_pages] if max_pages else reader.pages
    chunks = []
    for index, page in enumerate(pages, start=1):
        text = page.extract_text() or ""
        text = "\n".join(line.strip() for line in text.splitlines() if line.strip())
        if text:
            chunks.append(f"[{path.name} p.{index}]\n{text}")
    return "\n\n".join(chunks)


def extract_file_text(path: Path, max_pdf_pages: int | None = None) -> str:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return extract_pdf_text(path, max_pdf_pages)
    if suffix in {".txt", ".md", ".csv"}:
        return read_text(path)
    raise ValueError(f"unsupported input type: {path}")


def detect_kind(path: Path | None, explicit_kind: str | None = None) -> str:
    if explicit_kind:
        return explicit_kind
    if not path:
        return "text"
    name = path.name.lower()
    if "asr" in name or "transcript" in name:
        return "transcript"
    if path.suffix.lower() == ".pdf":
        return "courseware"
    return "text"


def split_text_units(text: str, source: str, kind: str) -> list[TextUnit]:
    units: list[TextUnit] = []
    paragraph_lines: list[str] = []

    def flush_paragraph() -> None:
        nonlocal paragraph_lines
        paragraph = " ".join(line.strip() for line in paragraph_lines if line.strip()).strip()
        if paragraph:
            units.append(TextUnit(source=source, kind=kind, text=paragraph))
        paragraph_lines = []

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            flush_paragraph()
            continue
        match = TIMESTAMP_LINE.match(line)
        if match:
            flush_paragraph()
            units.append(
                TextUnit(
                    source=source,
                    kind=kind,
                    text=line,
                    start_time=match.group("begin"),
                    end_time=match.group("end"),
                )
            )
        else:
            paragraph_lines.append(line)
    flush_paragraph()
    return units


def _chunk_id(source: str, index: int) -> str:
    safe = re.sub(r"[^0-9A-Za-z._-]+", "_", source).strip("_") or "source"
    return f"{safe}:{index:04d}"


def chunk_units(
    units: list[TextUnit],
    chunk_chars: int = 6000,
    overlap_chars: int = 700,
    min_chunk_chars: int = 1200,
) -> list[TextChunk]:
    if chunk_chars <= 0:
        raise ValueError("chunk_chars must be positive")
    if overlap_chars < 0:
        raise ValueError("overlap_chars must be zero or positive")
    if min_chunk_chars < 0:
        raise ValueError("min_chunk_chars must be zero or positive")

    chunks: list[TextChunk] = []
    current: list[TextUnit] = []
    current_chars = 0

    def emit() -> None:
        nonlocal current, current_chars
        if not current:
            return
        source = current[0].source
        kind = current[0].kind
        text = "\n".join(unit.text for unit in current).strip()
        timed_units = [unit for unit in current if unit.start_time or unit.end_time]
        index = len(chunks) + 1
        chunks.append(
            TextChunk(
                chunk_id=_chunk_id(source, index),
                source=source,
                kind=kind,
                index=index,
                text=text,
                char_count=len(text),
                start_time=timed_units[0].start_time if timed_units else "",
                end_time=timed_units[-1].end_time if timed_units else "",
            )
        )

        if overlap_chars == 0:
            current = []
            current_chars = 0
            return

        overlap: list[TextUnit] = []
        overlap_total = 0
        for unit in reversed(current):
            unit_len = len(unit.text) + 1
            if overlap and overlap_total + unit_len > overlap_chars:
                break
            overlap.append(unit)
            overlap_total += unit_len
        current = list(reversed(overlap))
        current_chars = sum(len(unit.text) + 1 for unit in current)

    for unit in units:
        unit_len = len(unit.text) + 1
        if current and current_chars + unit_len > chunk_chars and current_chars >= min_chunk_chars:
            emit()
        current.append(unit)
        current_chars += unit_len
        if current_chars >= chunk_chars:
            emit()
    if current:
        emit()
    return chunks


def chunk_text(
    text: str,
    source: str,
    kind: str = "text",
    chunk_chars: int = 6000,
    overlap_chars: int = 700,
    min_chunk_chars: int = 1200,
) -> list[TextChunk]:
    return chunk_units(
        split_text_units(text, source=source, kind=kind),
        chunk_chars=chunk_chars,
        overlap_chars=overlap_chars,
        min_chunk_chars=min_chunk_chars,
    )


def format_chunks_for_prompt(chunks: Iterable[TextChunk], heading: str) -> str:
    lines = [f"## {heading}"]
    for chunk in chunks:
        time_range = ""
        if chunk.start_time or chunk.end_time:
            time_range = f" time={chunk.start_time}-{chunk.end_time}"
        lines.append("")
        lines.append(f"### chunk={chunk.chunk_id} source={chunk.source} kind={chunk.kind}{time_range}")
        lines.append(chunk.text)
    return "\n".join(lines).strip()


def build_keyness_prompt(extra_prompt: str = "", extra_prompt_file: Path | None = None) -> str:
    parts = [DEFAULT_KEYNESS_PROMPT.strip()]
    if extra_prompt_file:
        parts.append(read_text(extra_prompt_file).strip())
    if extra_prompt:
        parts.append(extra_prompt.strip())
    return "\n\n额外关键性判断标准：\n".join(part for part in parts if part)


def write_jsonl(chunks: Iterable[TextChunk], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for chunk in chunks:
            handle.write(json.dumps(asdict(chunk), ensure_ascii=False) + "\n")


def write_markdown(chunks: Iterable[TextChunk], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(format_chunks_for_prompt(chunks, "Text Chunks") + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Split transcript/courseware text into stable chunks.")
    parser.add_argument("inputs", type=Path, nargs="+", help="PDF/TXT/MD/CSV files to chunk")
    parser.add_argument("--output", type=Path, default=Path("captures") / "study_chunks.jsonl")
    parser.add_argument("--format", choices=["jsonl", "md"], default="jsonl")
    parser.add_argument("--kind", choices=["transcript", "courseware", "text"])
    parser.add_argument("--chunk-chars", type=int, default=6000)
    parser.add_argument("--overlap-chars", type=int, default=700)
    parser.add_argument("--min-chunk-chars", type=int, default=1200)
    parser.add_argument("--max-pdf-pages", type=int)
    args = parser.parse_args()

    all_chunks: list[TextChunk] = []
    for input_path in args.inputs:
        path = input_path.resolve()
        text = extract_file_text(path, args.max_pdf_pages)
        kind = detect_kind(path, args.kind)
        all_chunks.extend(
            chunk_text(
                text,
                source=path.name,
                kind=kind,
                chunk_chars=args.chunk_chars,
                overlap_chars=args.overlap_chars,
                min_chunk_chars=args.min_chunk_chars,
            )
        )

    if args.format == "jsonl":
        write_jsonl(all_chunks, args.output)
    else:
        write_markdown(all_chunks, args.output)
    print(f"chunks={len(all_chunks)}")
    print(f"output={args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
