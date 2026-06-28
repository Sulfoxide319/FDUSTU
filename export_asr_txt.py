from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse


CAPTURES_DIR = Path("captures")
OUTPUT_PATH = CAPTURES_DIR / "asr_timestamp_text.txt"


def format_time(seconds: int | float) -> str:
    seconds = int(seconds)
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def find_latest_transcript_json() -> Path | None:
    matches = sorted(
        (
            path
            for path in CAPTURES_DIR.glob("*search-trans-result*.json")
            if not path.name.endswith(".meta.json")
        ),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    return matches[0] if matches else None


def find_transcript_jsons() -> list[Path]:
    return sorted(
        (
            path
            for path in CAPTURES_DIR.glob("*search-trans-result*.json")
            if not path.name.endswith(".meta.json")
        ),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )


def sub_id_for_transcript(path: Path) -> str:
    meta_path = path.with_name(path.stem + ".meta.json")
    if not meta_path.exists():
        return "unknown"
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        query = parse_qs(urlparse(meta.get("url", "")).query)
        return query.get("sub_id", ["unknown"])[0] or "unknown"
    except Exception:
        return "unknown"


def iter_segments(payload: dict[str, Any]) -> list[dict[str, Any]]:
    segments: list[dict[str, Any]] = []
    for item in payload.get("list", []):
        for segment in item.get("all_content", []):
            text = str(segment.get("Text", "")).strip()
            if text:
                segments.append(segment)
    return sorted(segments, key=lambda item: item.get("BeginSec", 0))


def render_lines(source: Path) -> list[str]:
    payload = json.loads(source.read_text(encoding="utf-8"))
    segments = iter_segments(payload)

    lines = []
    for segment in segments:
        begin = format_time(segment.get("BeginSec", 0))
        end = format_time(segment.get("EndSec", 0))
        text = " ".join(str(segment.get("Text", "")).split())
        lines.append(f"[{begin}-{end}] {text}")
    return lines


def export_one(source: Path, output_path: Path) -> int:
    lines = render_lines(source)
    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return len(lines)


def main() -> int:
    sources = find_transcript_jsons()
    if not sources:
        print("No search-trans-result JSON found in captures.")
        return 1

    latest = sources[0]
    latest_count = export_one(latest, OUTPUT_PATH)
    print(f"Latest source: {latest}")
    print(f"Exported {latest_count} ASR lines to {OUTPUT_PATH}")

    exported_by_sub_id: set[str] = set()
    for source in sources:
        sub_id = sub_id_for_transcript(source)
        if sub_id in exported_by_sub_id:
            continue
        exported_by_sub_id.add(sub_id)
        output_path = CAPTURES_DIR / f"asr_sub_{sub_id}_timestamp_text.txt"
        count = export_one(source, output_path)
        print(f"Exported sub_id={sub_id} ({count} ASR lines) to {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
