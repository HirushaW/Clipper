"""Google access (YouTube + Drive read-only) from one refresh token, and the Drive queue."""

from __future__ import annotations

import json
import time
import urllib.parse
from pathlib import Path

from .http import ApiError, env, form, request

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/drive.readonly",
]
DRIVE = "https://www.googleapis.com/drive/v3"
FOLDER = "application/vnd.google-apps.folder"


class Google:
    def __init__(self):
        self._token = None
        self._at = 0.0

    def headers(self) -> dict:
        if not self._token or time.time() - self._at > 3000:
            try:
                data = form("https://oauth2.googleapis.com/token", {
                    "client_id": env("YT_CLIENT_ID"), "client_secret": env("YT_CLIENT_SECRET"),
                    "refresh_token": env("YT_REFRESH_TOKEN"), "grant_type": "refresh_token"})
            except ApiError as exc:
                if "invalid_grant" in str(exc):
                    raise ApiError("Google sign-in expired or revoked (invalid_grant). Re-run "
                                   "`python -m clipper.engage.auth_youtube` and update the YT_REFRESH_TOKEN secret. "
                                   "If this keeps happening every 7 days, the OAuth app is still in Testing: "
                                   "set it to In production.") from None
                raise
            self._token, self._at = data["access_token"], time.time()
        return {"Authorization": f"Bearer {self._token}"}

    # ---- Drive -------------------------------------------------------------------------------------------
    def _list(self, q: str, fields: str) -> list:
        out, page = [], None
        while True:
            params = {"q": q, "fields": f"nextPageToken,files({fields})", "pageSize": 200,
                      "supportsAllDrives": "true", "includeItemsFromAllDrives": "true"}
            if page:
                params["pageToken"] = page
            data = request(f"{DRIVE}/files?" + urllib.parse.urlencode(params), headers=self.headers())
            out += data.get("files", [])
            page = data.get("nextPageToken")
            if not page:
                return out

    def scan(self, root_id: str) -> list:
        """Every clip (.mp4) under the root folder, oldest first, with its folder's clips.json info if any."""
        clips, queue, seen = [], [(root_id, "")], set()
        while queue:
            folder, path = queue.pop(0)
            if folder in seen:
                continue
            seen.add(folder)
            files = self._list(f"'{folder}' in parents and trashed=false", "id,name,mimeType,size,createdTime")
            report = {}
            for f in files:
                if f["name"] == "clips.json":
                    try:
                        report = json.loads(self.download_bytes(f["id"]).decode("utf-8"))
                    except (ApiError, ValueError):
                        report = {}
            by_file = {c.get("file"): c for c in report.get("clips", []) if isinstance(c, dict)}
            for f in files:
                if f["mimeType"] == FOLDER:
                    queue.append((f["id"], f"{path}/{f['name']}"))
                elif f["name"].lower().endswith(".mp4"):
                    info = by_file.get(f["name"], {})
                    clips.append({"id": f["id"], "name": f["name"], "folder": path.strip("/"),
                                  "size": int(f.get("size", 0)), "created": f["createdTime"],
                                  "title": info.get("title"), "source": report.get("source"),
                                  "channel": (report.get("info") or {}).get("channel") or info.get("channel"),
                                  "video_title": info.get("video_title") or (report.get("info") or {}).get("title")})
        return sorted(clips, key=lambda c: c["created"])

    def download_bytes(self, file_id: str) -> bytes:
        body, _ = request(f"{DRIVE}/files/{file_id}?alt=media&supportsAllDrives=true", headers=self.headers(), raw=True)
        return body

    def download(self, file_id: str, dest: Path) -> Path:
        dest.write_bytes(self.download_bytes(file_id))
        return dest
