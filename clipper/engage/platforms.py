"""Platform clients: YouTube Data API v3, Facebook Page and Instagram via the Meta Graph API.

Secrets come from environment variables only. See docs/ENGAGE.md for how to create them.
What each API can do:
  YouTube   read, reply, hold-for-review.  No API to like or heart comments (browser only).
  Facebook  read, reply, like, hide.
  Instagram read, reply, hide.             No API to like comments.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request

from .models import Comment

UA = "clutchclipz-engage/1.0"
TIMEOUT = 30


class PlatformError(RuntimeError):
    pass


class Unsupported(Exception):
    """The platform API has no endpoint for this action."""


def _http(url: str, data: dict | None = None, headers: dict | None = None, method: str | None = None) -> dict:
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, headers={"User-Agent": UA, **(headers or {})},
                                 method=method or ("POST" if body is not None else "GET"))
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            raw = resp.read().decode("utf-8", "replace")
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:400]
        raise PlatformError(f"HTTP {exc.code}: {detail}") from None
    except urllib.error.URLError as exc:
        raise PlatformError(f"network error: {exc.reason}") from None


def _env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise PlatformError(f"{name} is not set")
    return value


class Platform:
    name = ""
    can_like = False

    def fetch_new(self, limit_posts: int = 10) -> list:
        raise NotImplementedError

    def reply(self, comment_id: str, text: str) -> str:
        raise NotImplementedError

    def like(self, comment_id: str) -> None:
        raise Unsupported(f"{self.name} has no API to like comments")

    def hide(self, comment_id: str) -> None:
        raise Unsupported(f"{self.name} hide is not available")


class YouTube(Platform):
    name = "youtube"
    API = "https://www.googleapis.com/youtube/v3"

    def __init__(self):
        self._token = None
        self._channel = None

    def _auth(self) -> dict:
        if not self._token:
            data = _http("https://oauth2.googleapis.com/token", {
                "client_id": _env("YT_CLIENT_ID"), "client_secret": _env("YT_CLIENT_SECRET"),
                "refresh_token": _env("YT_REFRESH_TOKEN"), "grant_type": "refresh_token"})
            self._token = data["access_token"]
        return {"Authorization": f"Bearer {self._token}"}

    def _get(self, path: str, **params) -> dict:
        return _http(f"{self.API}/{path}?" + urllib.parse.urlencode(params), headers=self._auth())

    def channel_id(self) -> str:
        if not self._channel:
            self._channel = self._get("channels", part="id", mine="true")["items"][0]["id"]
        return self._channel

    def fetch_new(self, limit_posts: int = 10) -> list:
        own = self.channel_id()
        data = self._get("commentThreads", part="snippet,replies", allThreadsRelatedToChannelId=own,
                         order="time", maxResults=min(100, limit_posts * 10), textFormat="plainText")
        out = []
        for item in data.get("items", []):
            top = item["snippet"]["topLevelComment"]
            snip = top["snippet"]
            if (snip.get("authorChannelId") or {}).get("value") == own:
                continue
            replies = (item.get("replies") or {}).get("comments", [])
            if any((r["snippet"].get("authorChannelId") or {}).get("value") == own for r in replies):
                continue
            out.append(Comment("youtube", top["id"], snip.get("videoId", ""), snip.get("authorDisplayName", ""),
                               snip.get("textOriginal") or snip.get("textDisplay", ""), snip.get("publishedAt", ""),
                               likes=int(snip.get("likeCount", 0)), can_hide=True))
        return out

    def reply(self, comment_id: str, text: str) -> str:
        body = json.dumps({"snippet": {"parentId": comment_id, "textOriginal": text}}).encode()
        req = urllib.request.Request(f"{self.API}/comments?part=snippet", data=body, method="POST",
                                     headers={"User-Agent": UA, "Content-Type": "application/json", **self._auth()})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                return json.loads(resp.read().decode()).get("id", "")
        except urllib.error.HTTPError as exc:
            raise PlatformError(f"HTTP {exc.code}: {exc.read().decode('utf-8', 'replace')[:400]}") from None

    def hide(self, comment_id: str) -> None:
        _http(f"{self.API}/comments/setModerationStatus?" + urllib.parse.urlencode(
            {"id": comment_id, "moderationStatus": "heldForReview"}), data={}, headers=self._auth())


class Facebook(Platform):
    name = "facebook"
    can_like = True

    def __init__(self):
        self.version = os.environ.get("META_GRAPH_VERSION", "v23.0")
        self.base = f"https://graph.facebook.com/{self.version}"

    def _get(self, path: str, **params) -> dict:
        params["access_token"] = _env("META_PAGE_TOKEN")
        return _http(f"{self.base}/{path}?" + urllib.parse.urlencode(params))

    def _post(self, path: str, **params) -> dict:
        params["access_token"] = _env("META_PAGE_TOKEN")
        return _http(f"{self.base}/{path}", params)

    def fetch_new(self, limit_posts: int = 10) -> list:
        page = _env("FB_PAGE_ID")
        posts = []
        for edge in ("posts", "video_reels"):
            try:
                posts += self._get(f"{page}/{edge}", fields="id,message,description,created_time",
                                   limit=limit_posts).get("data", [])
            except PlatformError:
                continue                      # an edge may be unavailable for this Page; keep the others
        out = []
        for post in posts:
            title = (post.get("message") or post.get("description") or "")[:80]
            data = self._get(f"{post['id']}/comments", fields="id,message,from{id,name},created_time,like_count,"
                             "can_hide,can_like,user_likes,comments.limit(25){from{id}}",
                             filter="toplevel", order="reverse_chronological", limit=50)
            for c in data.get("data", []):
                sender = (c.get("from") or {})
                if sender.get("id") == page:
                    continue
                if any((r.get("from") or {}).get("id") == page for r in (c.get("comments") or {}).get("data", [])):
                    continue
                out.append(Comment("facebook", c["id"], post["id"], sender.get("name", ""), c.get("message", ""),
                                   c.get("created_time", ""), title, int(c.get("like_count", 0)),
                                   can_like=not c.get("user_likes", False) and c.get("can_like", True),
                                   can_hide=c.get("can_hide", True)))
        return out

    def reply(self, comment_id: str, text: str) -> str:
        return self._post(f"{comment_id}/comments", message=text).get("id", "")

    def like(self, comment_id: str) -> None:
        self._post(f"{comment_id}/likes")

    def hide(self, comment_id: str) -> None:
        self._post(comment_id, is_hidden="true")


class Instagram(Platform):
    name = "instagram"

    def __init__(self):
        self.version = os.environ.get("META_GRAPH_VERSION", "v23.0")
        self.base = f"https://graph.facebook.com/{self.version}"

    def _get(self, path: str, **params) -> dict:
        params["access_token"] = _env("META_PAGE_TOKEN")
        return _http(f"{self.base}/{path}?" + urllib.parse.urlencode(params))

    def _post(self, path: str, **params) -> dict:
        params["access_token"] = _env("META_PAGE_TOKEN")
        return _http(f"{self.base}/{path}", params)

    def fetch_new(self, limit_posts: int = 10) -> list:
        user = _env("IG_USER_ID")
        own = os.environ.get("IG_USERNAME", "clutchclipz_live").lower()
        out = []
        for media in self._get(f"{user}/media", fields="id,caption,timestamp,permalink",
                               limit=limit_posts).get("data", []):
            title = (media.get("caption") or "")[:80]
            data = self._get(f"{media['id']}/comments", fields="id,text,username,timestamp,like_count,"
                             "replies{id,username}", limit=50)
            for c in data.get("data", []):
                if (c.get("username") or "").lower() == own:
                    continue
                if any((r.get("username") or "").lower() == own for r in (c.get("replies") or {}).get("data", [])):
                    continue
                out.append(Comment("instagram", c["id"], media["id"], c.get("username", ""), c.get("text", ""),
                                   c.get("timestamp", ""), title, int(c.get("like_count", 0)), can_hide=True))
        return out

    def reply(self, comment_id: str, text: str) -> str:
        return self._post(f"{comment_id}/replies", message=text).get("id", "")

    def hide(self, comment_id: str) -> None:
        self._post(comment_id, hide="true")


def get_platform(name: str) -> Platform:
    return {"youtube": YouTube, "facebook": Facebook, "instagram": Instagram}[name]()
