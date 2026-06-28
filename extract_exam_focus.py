from __future__ import annotations

import csv
import json
import re
from pathlib import Path


COURSE_ID = "33024"
TENANT_CODE = "222"
CAPTURES_DIR = Path("captures")
OUTPUT_DIR = CAPTURES_DIR / "study_outputs"

KEYWORDS = (
    "\u8003\u8bd5",
    "\u91cd\u70b9",
    "\u91cd\u8981",
    "\u8981\u8003",
    "\u4f1a\u95ee",
    "\u8bb0\u7b14\u8bb0",
    "\u590d\u4e60",
    "\u671f\u672b",
    "\u4f5c\u4e1a",
    "\u4e60\u9898",
    "\u9898\u578b",
    "\u5377\u9762",
    "\u6210\u7ee9",
)


def format_time(seconds: int | float) -> str:
    seconds = int(seconds)
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def course_url(sub_id: str, seconds: int | float | None = None) -> str:
    url = (
        "https://icourse.fudan.edu.cn/livingroom"
        f"?course_id={COURSE_ID}&sub_id={sub_id}&tenant_code={TENANT_CODE}"
    )
    if seconds is not None:
        url += f"#t={int(seconds)}"
    return url


def lesson_title(path: Path) -> str:
    stem = path.name.replace(".search-trans-result.json", "")
    return re.sub(r"^\d+_\d+_", "", stem)


def segments(payload: dict) -> list[dict]:
    rows = []
    for item in payload.get("list", []):
        sub_id = str(item.get("sub_id", ""))
        for segment in item.get("all_content", []):
            text = " ".join(str(segment.get("Text", "")).split())
            if text:
                rows.append(
                    {
                        "sub_id": sub_id,
                        "begin": int(segment.get("BeginSec", 0)),
                        "end": int(segment.get("EndSec", 0)),
                        "text": text,
                    }
                )
    return sorted(rows, key=lambda row: row["begin"])


def context_window(rows: list[dict], index: int, radius: int = 2) -> str:
    start = max(0, index - radius)
    end = min(len(rows), index + radius + 1)
    return " ".join(row["text"] for row in rows[start:end])


def main() -> int:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    records = []

    for path in sorted(CAPTURES_DIR.glob("*.search-trans-result.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        rows = segments(payload)
        title = lesson_title(path)
        for index, row in enumerate(rows):
            if any(keyword in row["text"] for keyword in KEYWORDS):
                records.append(
                    {
                        "lesson": title,
                        "sub_id": row["sub_id"],
                        "begin": row["begin"],
                        "end": row["end"],
                        "time": format_time(row["begin"]),
                        "matched_text": row["text"],
                        "context": context_window(rows, index),
                        "course_url": course_url(row["sub_id"], row["begin"]),
                    }
                )

    csv_path = OUTPUT_DIR / "exam_focus_hits.csv"
    md_path = OUTPUT_DIR / "exam_focus_hits.md"

    with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["lesson", "sub_id", "time", "begin", "end", "matched_text", "context", "course_url"],
        )
        writer.writeheader()
        writer.writerows(records)

    lines = ["# Exam Focus Hits", ""]
    for record in records:
        lines.append(f"## {record['lesson']} {record['time']}")
        lines.append("")
        lines.append(f"- sub_id: `{record['sub_id']}`")
        lines.append(f"- url: {record['course_url']}")
        lines.append(f"- hit: {record['matched_text']}")
        lines.append(f"- context: {record['context']}")
        lines.append("")
    md_path.write_text("\n".join(lines), encoding="utf-8")

    print(f"records={len(records)}")
    print(f"csv={csv_path}")
    print(f"md={md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
