from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any


CAPTURES_DIR = Path("captures")


def format_time(seconds: int | float) -> str:
    seconds = int(seconds)
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def iter_segments(payload: dict[str, Any]) -> list[dict[str, Any]]:
    segments: list[dict[str, Any]] = []
    for item in payload.get("list", []):
        for segment in item.get("all_content", []):
            segments.append(segment)
    return sorted(segments, key=lambda item: item.get("BeginSec", 0))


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


def main() -> int:
    source = find_latest_transcript_json()
    if source is None:
        print("No search-trans-result JSON found in captures.")
        return 1

    payload = json.loads(source.read_text(encoding="utf-8"))
    segments = iter_segments(payload)

    txt_path = CAPTURES_DIR / "transcript_export.txt"
    csv_path = CAPTURES_DIR / "transcript_export.csv"

    txt_lines: list[str] = []
    with csv_path.open("w", encoding="utf-8-sig", newline="") as csv_file:
        writer = csv.writer(csv_file)
        writer.writerow(["begin", "end", "text", "translation"])
        for segment in segments:
            begin = format_time(segment.get("BeginSec", 0))
            end = format_time(segment.get("EndSec", 0))
            text = str(segment.get("Text", "")).strip()
            translation = str(segment.get("TransText", "")).strip()
            writer.writerow([begin, end, text, translation])

            txt_lines.append(f"[{begin}-{end}] {text}")
            if translation:
                txt_lines.append(f"  {translation}")
            txt_lines.append("")

    txt_path.write_text("\n".join(txt_lines), encoding="utf-8")
    print(f"Source: {source}")
    print(f"Exported {len(segments)} segments to {txt_path} and {csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
