"""Show and save the results: a table in the notebook, plus CSV and JSON files."""

from __future__ import annotations

import csv
import html
import json
from pathlib import Path

CSV_FIELDS = ["rank", "start_hms", "end_hms", "length", "title", "why", "final_score", "link", "ai_reason", "text"]

STUDIO_STEPS = """How to cut these clips online (nothing to download):
1. Open studio.youtube.com > Content and click your stream (it may be under the 'Live' tab).
2. Open 'Clips and Shorts' for that video and choose to make a Short.
3. Type the start and end time from the table, check the cut, add the title, publish.
   Repeat for each row. Tip: open a row's 'watch' link first to see the moment.
If 'Clips and Shorts' is missing on your account: open the stream in the YouTube app >
Remix > Edit into a Short (up to 60 s), and pick the same start time."""


def save(result: dict, folder: str | Path) -> dict:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"clips_{result['video_id']}"
    json_path = folder / f"{stem}.json"
    csv_path = folder / f"{stem}.csv"
    json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as handle:  # utf-8-sig: opens right in Excel
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for clip in result["clips"]:
            writer.writerow({k: clip.get(k, "") for k in CSV_FIELDS})
    return {"json": str(json_path), "csv": str(csv_path)}


def as_text(result: dict) -> str:
    lines = [f"Best moments in '{result['title']}'", ""]
    for clip in result["clips"]:
        lines.append(f"#{clip['rank']}  {clip['start_hms']} - {clip['end_hms']}  ({clip['length']:.0f} s)  "
                     f"{clip['title']}")
        lines.append(f"     why: {clip['why']}   score {clip['final_score']:.2f}   {clip['link']}")
    if result.get("notes"):
        lines += ["", "Notes:"] + [f" - {n}" for n in result["notes"]]
    return "\n".join(lines)


def as_html(result: dict) -> str:
    rows = []
    for clip in result["clips"]:
        rows.append(
            "<tr>"
            f"<td>{clip['rank']}</td>"
            f"<td><b>{html.escape(clip['start_hms'])}</b> &ndash; <b>{html.escape(clip['end_hms'])}</b>"
            f"<br><small>{clip['length']:.0f} s</small></td>"
            f"<td>{html.escape(clip['title'])}<br><small>{html.escape(clip['why'])}"
            f"{(' &middot; ' + html.escape(clip['ai_reason'])) if clip.get('ai_reason') else ''}</small></td>"
            f"<td><a href=\"{html.escape(clip['link'])}\" target=\"_blank\">watch</a></td>"
            "</tr>"
        )
    notes = "".join(f"<li>{html.escape(n)}</li>" for n in result.get("notes") or [])
    return (
        f"<h3>Best moments in {html.escape(result['title'])}</h3>"
        "<table style='border-collapse:collapse' border='1' cellpadding='6'>"
        "<tr><th>#</th><th>Start &ndash; End</th><th>Title / why</th><th>Link</th></tr>"
        + "".join(rows) + "</table>"
        + (f"<p><b>Notes</b></p><ul>{notes}</ul>" if notes else "")
    )
