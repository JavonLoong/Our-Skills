"""Render .speaker.json back into the documented .speaker.txt contract."""

from __future__ import annotations

import json
import sys
from pathlib import Path


def format_timestamp(seconds: float) -> str:
    milliseconds = int(round(float(seconds) * 1000))
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    whole_seconds, remainder = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{whole_seconds:02d}.{remainder:03d}"


def json_to_txt(json_path: str | Path, txt_path: str | Path | None = None) -> Path | None:
    json_path = Path(json_path)
    if txt_path is None:
        txt_path = json_path.with_name(json_path.name.replace(".speaker.json", ".speaker.txt"))
    txt_path = Path(txt_path)

    data = json.loads(json_path.read_text(encoding="utf-8"))
    utterances = data.get("utterances", [])
    if not isinstance(utterances, list) or not utterances:
        print(f"No utterances in {json_path}")
        return None

    lines: list[str] = []
    for item in utterances:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text", "")).strip()
        if not text:
            continue
        start = float(item.get("start", 0.0))
        end = max(start, float(item.get("end", start)))
        speaker = str(item.get("speaker") or "Speaker ?").strip() or "Speaker ?"
        lines.append(
            f"[{format_timestamp(start)} - {format_timestamp(end)}] {speaker}: {text}"
        )

    if not lines:
        print(f"No renderable utterances in {json_path}")
        return None

    txt_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[done] {len(lines)} lines -> {txt_path}")
    return txt_path


if __name__ == "__main__":
    for path in sys.argv[1:]:
        json_to_txt(path)
