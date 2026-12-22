"""Daily performance check from the platform APIs. Read-only."""

from __future__ import annotations

import urllib.parse

from .google import Google
from .http import ApiError, env, request
from .ledger import Ledger
from .publish import _meta_base


def collect(g: Google | None, ledger: Ledger, days: int = 14) -> list:
    rows = []
    posted = ledger.posted(days)
    yt_ids = [e["platforms"]["youtube"]["id"] for _, e in posted if "youtube" in e["platforms"]]
    yt = {}
    if yt_ids and g:
        for i in range(0, len(yt_ids), 50):
            q = urllib.parse.urlencode({"part": "statistics,status", "id": ",".join(yt_ids[i:i + 50])})
            for item in request(f"https://www.googleapis.com/youtube/v3/videos?{q}", headers=g.headers()).get("items", []):
                yt[item["id"]] = item
    for _, e in posted:
        row = {"title": e.get("title") or e["name"], "youtube": None, "facebook": None, "instagram": None, "flags": []}
        p = e["platforms"]
        if "youtube" in p:
            item = yt.get(p["youtube"]["id"])
            if item:
                st, status = item.get("statistics", {}), item.get("status", {})
                row["youtube"] = {"views": int(st.get("viewCount", 0)), "likes": int(st.get("likeCount", 0)),
                                  "comments": int(st.get("commentCount", 0))}
                if status.get("privacyStatus") != "public":
                    row["flags"].append(f"YouTube video is {status.get('privacyStatus')}, not public "
                                        "(API uploads stay private until the project passes YouTube's audit)")
            else:
                row["flags"].append("YouTube video not found (removed or blocked?)")
        try:
            if "instagram" in p:
                r = request(f"{_meta_base()}/{p['instagram']['id']}?" + urllib.parse.urlencode({
                    "fields": "like_count,comments_count", "access_token": env("META_PAGE_TOKEN")}))
                row["instagram"] = {"likes": r.get("like_count", 0), "comments": r.get("comments_count", 0)}
            if "facebook" in p:
                r = request(f"{_meta_base()}/{p['facebook']['id']}?" + urllib.parse.urlencode({
                    "fields": "views", "access_token": env("META_PAGE_TOKEN")}))
                row["facebook"] = {"views": r.get("views", 0)}
        except ApiError as exc:
            row["flags"].append(f"Meta stats unavailable: {str(exc)[:120]}")
        rows.append(row)
    return rows


def markdown(rows: list) -> str:
    out = ["# ClutchClipz daily performance", "", "| Clip | YT views | YT likes | FB views | IG likes | Notes |",
           "|---|---|---|---|---|---|"]
    for r in sorted(rows, key=lambda r: -((r["youtube"] or {}).get("views", 0))):
        yt, fb, ig = r["youtube"] or {}, r["facebook"] or {}, r["instagram"] or {}
        out.append(f"| {r['title'][:50]} | {yt.get('views', '-')} | {yt.get('likes', '-')} | {fb.get('views', '-')} | "
                   f"{ig.get('likes', '-')} | {'; '.join(r['flags'])} |")
    if rows:
        best = max(rows, key=lambda r: (r["youtube"] or {}).get("views", 0))
        out += ["", f"Best on YouTube: **{best['title'][:70]}**. Make more clips like it."]
    else:
        out += ["", "Nothing posted in the last 14 days."]
    return "\n".join(out)
