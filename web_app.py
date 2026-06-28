from __future__ import annotations

import argparse
import json
import os
import platform
import sys
import threading
import time
import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Any, Literal

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from learn_lesson import (
    DEFAULT_MODEL,
    TranscriptSource,
    build_prompt,
    call_deepseek,
    find_transcript,
    read_text,
    safe_label,
    trim_block,
    write_outputs,
)
from text_chunker import build_keyness_prompt, chunk_text, extract_file_text, format_chunks_for_prompt


ROOT = Path(__file__).resolve().parent
CAPTURES_DIR = ROOT / "captures"
NOTES_DIR = ROOT / "notes" / "auto"
FRONTEND_DIST = ROOT / "frontend" / "dist"
COURSEWARE_SUFFIXES = {".pdf", ".txt", ".md", ".csv"}
EXCLUDED_SCAN_DIRS = {
    ".git",
    ".venv",
    "__pycache__",
    "browser-profile",
    "node_modules",
    "dist",
    "captures",
    "notes",
}


class LessonItem(BaseModel):
    lesson_no: str
    sub_id: str
    title: str
    transcript_path: str
    modified_at: float


class CoursewareItem(BaseModel):
    path: str
    name: str
    suffix: str
    size: int
    modified_at: float


class StudyOptions(BaseModel):
    transcript_path: str
    courseware_paths: list[str] = Field(default_factory=list)
    focus: str = "期末复习、理解概念、整理考试重点"
    key_prompt: str = ""
    model: str = DEFAULT_MODEL
    max_tokens: int = 6000
    temperature: float = 0.2
    thinking: Literal["enabled", "disabled"] = "enabled"
    timeout: int = 180
    max_transcript_chars: int = 28000
    max_courseware_chars: int = 28000
    chunk_chars: int = 6000
    overlap_chars: int = 700
    min_chunk_chars: int = 1200
    max_pdf_pages: int | None = None


class ChunkPreview(BaseModel):
    transcript_chunk_count: int
    courseware_chunk_count: int
    estimated_prompt_chars: int
    transcript_chunks: list[dict[str, Any]]
    courseware_chunks: list[dict[str, Any]]
    has_extra_key_prompt: bool


class StudyRunResult(BaseModel):
    prompt_preview: str
    meta: dict[str, Any]
    output_path: str
    meta_path: str
    stats: dict[str, Any]


class StudyRunStatus(BaseModel):
    run_id: str
    status: Literal["queued", "running", "succeeded", "failed"]
    logs: list[str]
    created_at: float
    updated_at: float
    result: dict[str, Any] | None = None
    error: str | None = None


class NoteItem(BaseModel):
    note_id: str
    title: str
    path: str
    meta_path: str | None = None
    modified_at: float
    size: int


class NoteDetail(BaseModel):
    note_id: str
    title: str
    path: str
    markdown: str
    meta: dict[str, Any] | None = None


class _Args:
    def __init__(self, options: StudyOptions, output_dir: Path = NOTES_DIR) -> None:
        self.transcript = Path(options.transcript_path)
        self.lesson = None
        self.sub_id = None
        self.title = None
        self.courseware = [Path(path) for path in options.courseware_paths]
        self.output_dir = output_dir
        self.focus = options.focus
        self.key_prompt = options.key_prompt
        self.key_prompt_file = None
        self.model = options.model
        self.max_tokens = options.max_tokens
        self.temperature = options.temperature
        self.thinking = options.thinking
        self.timeout = options.timeout
        self.max_transcript_chars = options.max_transcript_chars
        self.max_courseware_chars = options.max_courseware_chars
        self.chunk_chars = options.chunk_chars
        self.overlap_chars = options.overlap_chars
        self.min_chunk_chars = options.min_chunk_chars
        self.max_pdf_pages = options.max_pdf_pages
        self.dry_run = False


app = FastAPI(title="Course Study Assistant", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

RUNS: dict[str, dict[str, Any]] = {}
RUNS_LOCK = threading.Lock()


def _relative(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return str(path.resolve())


def _resolve_workspace_path(raw_path: str) -> Path:
    path = Path(raw_path)
    if not path.is_absolute():
        path = ROOT / path
    try:
        resolved = path.resolve()
    except OSError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid path: {raw_path}") from exc
    if not resolved.exists():
        raise HTTPException(status_code=400, detail=f"File not found: {raw_path}")
    return resolved


def _parse_transcript(path: Path) -> TranscriptSource:
    args = argparse.Namespace(transcript=path, lesson=None, sub_id=None, title=None)
    try:
        return find_transcript(args)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _chunk_courseware(options: StudyOptions) -> list[Any]:
    chunks = []
    remaining_chars = options.max_courseware_chars
    for raw_path in options.courseware_paths:
        path = _resolve_workspace_path(raw_path)
        if path.suffix.lower() not in COURSEWARE_SUFFIXES:
            raise HTTPException(status_code=400, detail=f"Unsupported courseware type: {path.name}")
        try:
            content = f"# {path.name}\n\n{extract_file_text(path, options.max_pdf_pages)}"
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Could not read {path.name}: {exc}") from exc
        if remaining_chars <= 0:
            break
        content = trim_block(f"courseware {path.name}", content, min(len(content), remaining_chars))
        remaining_chars -= len(content)
        chunks.extend(
            chunk_text(
                content,
                source=path.name,
                kind="courseware",
                chunk_chars=options.chunk_chars,
                overlap_chars=options.overlap_chars,
                min_chunk_chars=options.min_chunk_chars,
            )
        )
    return chunks


def _build_context(options: StudyOptions) -> tuple[TranscriptSource, list[Any], list[Any], list[dict[str, str]], dict[str, Any]]:
    transcript_path = _resolve_workspace_path(options.transcript_path)
    transcript = _parse_transcript(transcript_path)
    try:
        transcript_text = trim_block("transcript", read_text(transcript.path), options.max_transcript_chars)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not read transcript: {exc}") from exc

    transcript_chunks = chunk_text(
        transcript_text,
        source=transcript.path.name,
        kind="transcript",
        chunk_chars=options.chunk_chars,
        overlap_chars=options.overlap_chars,
        min_chunk_chars=options.min_chunk_chars,
    )
    courseware_chunks = _chunk_courseware(options)
    transcript_prompt = format_chunks_for_prompt(transcript_chunks, "Transcript Chunks")
    courseware_prompt = format_chunks_for_prompt(courseware_chunks, "Courseware Chunks")
    keyness_prompt = build_keyness_prompt(options.key_prompt, None)
    messages = build_prompt(transcript, transcript_prompt, courseware_prompt, options.focus, keyness_prompt)
    stats = {
        "transcript_chunk_count": len(transcript_chunks),
        "courseware_chunk_count": len(courseware_chunks),
        "estimated_prompt_chars": sum(len(message["content"]) for message in messages),
        "has_extra_key_prompt": bool(options.key_prompt.strip()),
    }
    return transcript, transcript_chunks, courseware_chunks, messages, stats


def _args_for(options: StudyOptions) -> _Args:
    return _Args(options)


def _meta_path_for(output_path: Path) -> Path:
    return output_path.with_suffix(".meta.json")


def _write_dry_run(options: StudyOptions) -> StudyRunResult:
    transcript, transcript_chunks, courseware_chunks, messages, stats = _build_context(options)
    args = _args_for(options)
    args.dry_run = True
    preview = "## DeepSeek Prompt Preview\n\n```text\n" + messages[-1]["content"][:6000] + "\n```\n"
    output_path = write_outputs(transcript, preview, args, {"messages": messages, "stats": stats})
    meta_path = _meta_path_for(output_path)
    return StudyRunResult(
        prompt_preview=messages[-1]["content"],
        meta=json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {},
        output_path=_relative(output_path),
        meta_path=_relative(meta_path),
        stats={
            **stats,
            "transcript_preview": [asdict(chunk) for chunk in transcript_chunks[:3]],
            "courseware_preview": [asdict(chunk) for chunk in courseware_chunks[:3]],
        },
    )


def _generate_note(options: StudyOptions) -> StudyRunResult:
    api_key = os.environ.get("DEEPSEEK_API_KEY")
    if not api_key:
        raise RuntimeError("DEEPSEEK_API_KEY is not set. Dry-run is still available.")

    transcript, transcript_chunks, courseware_chunks, messages, stats = _build_context(options)
    note = call_deepseek(
        messages=messages,
        api_key=api_key,
        model=options.model,
        max_tokens=options.max_tokens,
        temperature=options.temperature,
        thinking=options.thinking,
        timeout=options.timeout,
    )
    args = _args_for(options)
    output_path = write_outputs(transcript, note, args, {"messages": messages, "stats": stats})
    meta_path = _meta_path_for(output_path)
    return StudyRunResult(
        prompt_preview=messages[-1]["content"],
        meta=json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {},
        output_path=_relative(output_path),
        meta_path=_relative(meta_path),
        stats={
            **stats,
            "transcript_preview": [asdict(chunk) for chunk in transcript_chunks[:3]],
            "courseware_preview": [asdict(chunk) for chunk in courseware_chunks[:3]],
        },
    )


def _set_run(run_id: str, **updates: Any) -> None:
    with RUNS_LOCK:
        record = RUNS[run_id]
        record.update(updates)
        record["updated_at"] = time.time()


def _append_log(run_id: str, message: str) -> None:
    with RUNS_LOCK:
        RUNS[run_id]["logs"].append(message)
        RUNS[run_id]["updated_at"] = time.time()


def _run_generation(run_id: str, options: StudyOptions) -> None:
    try:
        _set_run(run_id, status="running")
        _append_log(run_id, "Preparing transcript and courseware chunks.")
        _append_log(run_id, "Calling DeepSeek API.")
        result = _generate_note(options)
        _append_log(run_id, f"Saved note to {result.output_path}.")
        _set_run(run_id, status="succeeded", result=result.model_dump())
    except Exception as exc:
        _append_log(run_id, f"Failed: {exc}")
        _set_run(run_id, status="failed", error=str(exc))


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "ok": True,
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "deepseek_key_present": bool(os.environ.get("DEEPSEEK_API_KEY")),
        "default_model": os.environ.get("DEEPSEEK_MODEL", DEFAULT_MODEL),
    }


@app.get("/api/lessons", response_model=list[LessonItem])
def lessons() -> list[LessonItem]:
    items = []
    for path in sorted(CAPTURES_DIR.glob("*_asr_timestamp_text.txt")):
        source = _parse_transcript(path)
        stat = path.stat()
        items.append(
            LessonItem(
                lesson_no=source.lesson_no,
                sub_id=source.sub_id,
                title=source.title,
                transcript_path=_relative(path),
                modified_at=stat.st_mtime,
            )
        )
    return sorted(items, key=lambda item: item.modified_at, reverse=True)


@app.get("/api/files/courseware", response_model=list[CoursewareItem])
def courseware_files() -> list[CoursewareItem]:
    items: list[CoursewareItem] = []
    for path in ROOT.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in COURSEWARE_SUFFIXES:
            continue
        if any(part in EXCLUDED_SCAN_DIRS for part in path.relative_to(ROOT).parts):
            continue
        stat = path.stat()
        items.append(
            CoursewareItem(
                path=_relative(path),
                name=path.name,
                suffix=path.suffix.lower(),
                size=stat.st_size,
                modified_at=stat.st_mtime,
            )
        )
    return sorted(items, key=lambda item: (item.suffix != ".pdf", item.path.lower()))


@app.post("/api/chunks/preview", response_model=ChunkPreview)
def chunks_preview(options: StudyOptions) -> ChunkPreview:
    _, transcript_chunks, courseware_chunks, messages, stats = _build_context(options)
    return ChunkPreview(
        transcript_chunk_count=stats["transcript_chunk_count"],
        courseware_chunk_count=stats["courseware_chunk_count"],
        estimated_prompt_chars=stats["estimated_prompt_chars"],
        transcript_chunks=[asdict(chunk) for chunk in transcript_chunks[:5]],
        courseware_chunks=[asdict(chunk) for chunk in courseware_chunks[:5]],
        has_extra_key_prompt=stats["has_extra_key_prompt"],
    )


@app.post("/api/study-runs/dry-run", response_model=StudyRunResult)
def dry_run(options: StudyOptions) -> StudyRunResult:
    return _write_dry_run(options)


@app.post("/api/study-runs")
def create_study_run(options: StudyOptions, background_tasks: BackgroundTasks) -> dict[str, str]:
    if not os.environ.get("DEEPSEEK_API_KEY"):
        raise HTTPException(status_code=400, detail="DEEPSEEK_API_KEY is not set. Dry-run is still available.")
    run_id = uuid.uuid4().hex
    now = time.time()
    with RUNS_LOCK:
        RUNS[run_id] = {
            "run_id": run_id,
            "status": "queued",
            "logs": ["Queued study run."],
            "created_at": now,
            "updated_at": now,
            "result": None,
            "error": None,
        }
    background_tasks.add_task(_run_generation, run_id, options)
    return {"run_id": run_id}


@app.get("/api/study-runs/{run_id}", response_model=StudyRunStatus)
def study_run(run_id: str) -> StudyRunStatus:
    with RUNS_LOCK:
        record = RUNS.get(run_id)
        if not record:
            raise HTTPException(status_code=404, detail=f"Unknown run: {run_id}")
        return StudyRunStatus(**record)


@app.get("/api/notes", response_model=list[NoteItem])
def notes() -> list[NoteItem]:
    NOTES_DIR.mkdir(parents=True, exist_ok=True)
    items = []
    for path in sorted(NOTES_DIR.glob("*.md")):
        stat = path.stat()
        meta_path = _meta_path_for(path)
        items.append(
            NoteItem(
                note_id=path.stem,
                title=path.stem,
                path=_relative(path),
                meta_path=_relative(meta_path) if meta_path.exists() else None,
                modified_at=stat.st_mtime,
                size=stat.st_size,
            )
        )
    return sorted(items, key=lambda item: item.modified_at, reverse=True)


@app.get("/api/notes/{note_id}", response_model=NoteDetail)
def note_detail(note_id: str) -> NoteDetail:
    safe = safe_label(note_id, 180)
    if safe != note_id:
        raise HTTPException(status_code=400, detail="Invalid note id.")
    path = NOTES_DIR / f"{note_id}.md"
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"Note not found: {note_id}")
    meta_path = _meta_path_for(path)
    meta = None
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            meta = {"error": "Could not parse meta JSON."}
    return NoteDetail(
        note_id=note_id,
        title=note_id,
        path=_relative(path),
        markdown=path.read_text(encoding="utf-8"),
        meta=meta,
    )


if FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")


@app.get("/")
def index() -> Any:
    if FRONTEND_DIST.exists():
        return FileResponse(FRONTEND_DIST / "index.html")
    return {"ok": True, "message": "Frontend is not built yet. Run npm install and npm run build in frontend/."}


def main() -> int:
    import uvicorn

    uvicorn.run("web_app:app", host="127.0.0.1", port=8766, reload=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
