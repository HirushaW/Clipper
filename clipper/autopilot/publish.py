"""Publishers: YouTube Shorts (Data API), Facebook Page Reels and Instagram Reels (Graph API)."""

from __future__ import annotations

import json
import os
import time
import urllib.parse
from pathlib import Path

from .google import Google
from .http import ApiError, env, form, request


def youtube(g: Google, path: Path, meta: dict) -> tuple[str, str]:
    size = path.stat().st_size
    body = json.dumps({
        "snippet": {"title": meta["yt_title"], "description": meta["yt_description"], "categoryId": "20",
                    "tags": ["gaming", "clutch", "shorts"]},
        "status": {"privacyStatus": os.environ.get("YT_PRIVACY", "public"), "selfDeclaredMadeForKids": False},
    }).encode()
    _, hdrs = request("https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
                      data=body, method="POST", raw=True, headers={
                          **g.headers(), "Content-Type": "application/json; charset=UTF-8",
                          "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(size)})
    loc = {k.lower(): v for k, v in hdrs.items()}.get("location")
    if not loc:
        raise ApiError("YouTube did not return an upload URL")
    res = request(loc, data=path.read_bytes(), method="PUT", timeout=900,
                  headers={"Content-Type": "video/mp4", "Content-Length": str(size)})
    vid = res["id"]
    return vid, f"https://youtube.com/shorts/{vid}"


def _meta_base() -> str:
    return f"https://graph.facebook.com/{os.environ.get('META_GRAPH_VERSION', 'v23.0')}"


def facebook(path: Path, meta: dict) -> tuple[str, str]:
    page, token = env("FB_PAGE_ID"), env("META_PAGE_TOKEN")
    base = _meta_base()
    start = form(f"{base}/{page}/video_reels", {"upload_phase": "start", "access_token": token})
    vid, up = start["video_id"], start["upload_url"]
    size = path.stat().st_size
    request(up, data=path.read_bytes(), method="POST", timeout=900, headers={
        "Authorization": f"OAuth {token}", "offset": "0", "file_size": str(size)})
    form(f"{base}/{page}/video_reels", {"upload_phase": "finish", "video_id": vid, "video_state": "PUBLISHED",
                                        "description": meta["caption"], "access_token": token})
    for _ in range(30):                      # wait until Facebook finished processing
        st = request(f"{base}/{vid}?" + urllib.parse.urlencode({"fields": "status", "access_token": token}))
        phase = (st.get("status") or {}).get("video_status")
        if phase in ("ready", "published"):
            break
        if phase == "error":
            raise ApiError(f"Facebook rejected the reel: {json.dumps(st.get('status'))[:300]}")
        time.sleep(10)
    return vid, f"https://www.facebook.com/reel/{vid}"


def instagram(path: Path, meta: dict) -> tuple[str, str]:
    user, token = env("IG_USER_ID"), env("META_PAGE_TOKEN")
    base = _meta_base()
    c = form(f"{base}/{user}/media", {"media_type": "REELS", "upload_type": "resumable",
                                      "caption": meta["caption"], "share_to_feed": "true", "access_token": token})
    cid, up = c["id"], c["uri"]
    size = path.stat().st_size
    request(up, data=path.read_bytes(), method="POST", timeout=900, headers={
        "Authorization": f"OAuth {token}", "offset": "0", "file_size": str(size)})
    for _ in range(40):
        st = request(f"{base}/{cid}?" + urllib.parse.urlencode({"fields": "status_code,status", "access_token": token}))
        code = st.get("status_code")
        if code == "FINISHED":
            break
        if code in ("ERROR", "EXPIRED"):
            raise ApiError(f"Instagram could not process the reel: {st.get('status')}")
        time.sleep(10)
    else:
        raise ApiError("Instagram is still processing the reel; will retry next run")
    pub = form(f"{base}/{user}/media_publish", {"creation_id": cid, "access_token": token})
    media = pub["id"]
    link = request(f"{base}/{media}?" + urllib.parse.urlencode({"fields": "permalink", "access_token": token}))
    return media, link.get("permalink", "")
