"""Sign in to your own YouTube channel and read data with Google's official APIs.

Nothing here downloads video. Calls used (YouTube Data API v3 quota: 10,000 units/day):
  channels.list 1 · videos.list 1 · captions.list 50 · captions.download 200 ·
  liveChatMessages.list 5 per call. YouTube Analytics API reports.query has its own quota.
"""

from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .timeutil import parse_iso_duration, parse_rfc3339

SCOPES = [
    # read captions (captions.list/download need this scope), video details and live chat
    "https://www.googleapis.com/auth/youtube.force-ssl",
    # read audience retention and live viewer numbers
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]
REDIRECT_URI = "http://localhost"
# Google may return the scopes in another order; don't treat that as an error
os.environ.setdefault("OAUTHLIB_RELAX_TOKEN_SCOPE", "1")

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


class ClipperError(RuntimeError):
    """An error with a message meant for the user."""


# ------------------------------------------------------------------ video id

def parse_video_id(text: str) -> str:
    """Accept a video id or any common YouTube link (watch, youtu.be, live, shorts, embed)."""
    value = (text or "").strip()
    if _ID_RE.match(value):
        return value
    try:
        url = urlparse(value if "://" in value else "https://" + value)
    except ValueError:
        url = None
    if url and url.netloc:
        host = url.netloc.lower().split(":")[0]
        if host.endswith("youtu.be"):
            candidate = url.path.strip("/").split("/")[0]
            if _ID_RE.match(candidate):
                return candidate
        if "youtube" in host:
            query = parse_qs(url.query)
            if "v" in query and _ID_RE.match(query["v"][0]):
                return query["v"][0]
            parts = [p for p in url.path.split("/") if p]
            for marker in ("live", "shorts", "embed", "v", "video"):
                if marker in parts:
                    index = parts.index(marker)
                    if index + 1 < len(parts) and _ID_RE.match(parts[index + 1]):
                        return parts[index + 1]
    raise ClipperError(f"Could not find a YouTube video id in: {text!r}. Paste the stream's link.")


# ------------------------------------------------------------------ sign in

def load_client_config(text_or_path: str) -> dict:
    """Read the OAuth client JSON you downloaded from Google Cloud (Desktop app type)."""
    raw = text_or_path
    if raw and not raw.lstrip().startswith("{") and Path(raw).is_file():
        raw = Path(raw).read_text(encoding="utf-8")
    try:
        config = json.loads(raw)
    except (TypeError, json.JSONDecodeError) as exc:
        raise ClipperError("The OAuth client file is not valid JSON. Download it again from Google Cloud "
                           "(APIs & Services > Credentials > your Desktop client > Download JSON).") from exc
    if "web" in config and "installed" not in config:
        raise ClipperError("This OAuth client is a 'Web application'. Create a new OAuth client of type "
                           "'Desktop app' and use its JSON instead (see docs/ONLINE_SETUP.md, step 5).")
    if "installed" not in config or "client_id" not in config["installed"]:
        raise ClipperError("This JSON is not an OAuth client file. Use the file from Google Cloud > "
                           "Credentials > OAuth 2.0 Client IDs > Desktop app > Download JSON.")
    return config


def start_sign_in(client_config: dict):
    """Return (flow, url). Open the url, allow access, then copy the address of the page
    that fails to load (it starts with http://localhost) and give it to finish_sign_in."""
    from google_auth_oauthlib.flow import Flow

    flow = Flow.from_client_config(client_config, scopes=SCOPES, redirect_uri=REDIRECT_URI,
                                   autogenerate_code_verifier=True)
    url, _state = flow.authorization_url(access_type="offline", prompt="consent")
    return flow, url


def _extract_code(pasted: str) -> str:
    value = (pasted or "").strip().strip('"').strip("'")
    if not value:
        raise ClipperError("Nothing was pasted. Copy the whole address from the browser bar.")
    if "@" in value and "code=" not in value:
        raise ClipperError("That looks like an email address. Don't type your email here: after you press "
                           "Continue on Google's page, a page that does NOT load opens. Copy the address "
                           "from the top of that page (it starts with http://localhost) and paste it.")
    if "code=" in value:
        query = parse_qs(urlparse(value).query)
        if "error" in query:
            raise ClipperError(f"Google refused the sign-in: {query['error'][0]}. Run the sign-in cell again.")
        if "code" in query:
            return query["code"][0]
    if value.startswith("http"):
        query = parse_qs(urlparse(value).query)
        if "error" in query:
            raise ClipperError(f"Google refused the sign-in: {query['error'][0]}. Run the sign-in cell again.")
        raise ClipperError("That address has no 'code=' in it. Copy the address of the page that opened "
                           "after you pressed Continue (it starts with http://localhost).")
    if " " in value or len(value) < 20:
        raise ClipperError("That doesn't look like the address or code from Google. Copy the whole address "
                           "of the page that did not load (it starts with http://localhost).")
    return value  # the user pasted only the code


def finish_sign_in(flow, pasted: str):
    """Exchange the pasted address (or code) for credentials and check both permissions were given."""
    code = _extract_code(pasted)
    try:
        flow.fetch_token(code=code)
    except Exception as exc:
        raise ClipperError(f"Sign-in failed ({exc}). The code works once and expires in minutes: "
                           "run the sign-in cell again and paste the new address quickly.") from exc
    creds = flow.credentials
    if check_scopes(creds):
        print("Note: the YouTube Analytics permission was not ticked, so retention and live viewer "
              "data will be skipped. Run sign-in again and tick all boxes to include them.")
    return creds


def check_scopes(creds) -> list[str]:
    """Raise if the YouTube permission is missing; return other missing scopes (analytics is optional)."""
    granted = set(getattr(creds, "granted_scopes", None) or getattr(creds, "scopes", None) or [])
    if not granted:
        return []  # Google did not report scopes; the API calls will tell us if one is missing
    missing = [s for s in SCOPES if s not in granted]
    if SCOPES[0] in missing:
        raise ClipperError("You did not tick the YouTube permission on Google's screen. Run the sign-in "
                           "cell again and tick all boxes.")
    return missing


def credentials_to_json(creds) -> str:
    return creds.to_json()


def credentials_from_json(text: str):
    """Load saved credentials and refresh them. Returns None if they no longer work."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    try:
        creds = Credentials.from_authorized_user_info(json.loads(text), SCOPES)
    except Exception:
        return None
    if creds.valid:
        return creds
    if creds.refresh_token:
        try:
            creds.refresh(Request())
            return creds
        except Exception:
            return None  # e.g. Testing-mode tokens expire after 7 days: sign in again
    return None


def build_services(creds):
    """Return (youtube, analytics) API clients. Uses the API definitions bundled with the library."""
    from googleapiclient.discovery import build

    youtube = build("youtube", "v3", credentials=creds, cache_discovery=False)
    analytics = build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False)
    return youtube, analytics


# ------------------------------------------------------------------ errors

def explain_http_error(exc) -> str:
    """Short, plain-English reason for a googleapiclient HttpError."""
    status = getattr(getattr(exc, "resp", None), "status", None)
    reason, message = "", str(exc)
    try:
        payload = json.loads(exc.content.decode("utf-8"))
        error = payload.get("error", {})
        message = error.get("message", message)
        details = error.get("errors") or []
        if details:
            reason = details[0].get("reason", "")
    except Exception:
        pass
    if reason in ("quotaExceeded", "dailyLimitExceeded") or "quota" in message.lower():
        return "Daily YouTube API quota used up. It resets at midnight Pacific Time; try again tomorrow."
    if reason == "accessNotConfigured" or "has not been used in project" in message or "disabled" in message:
        return ("An API is not switched on in your Google Cloud project. Enable both 'YouTube Data API v3' and "
                "'YouTube Analytics API' (docs/ONLINE_SETUP.md, step 2), wait 2 minutes, and run again.")
    if status == 401:
        return "Your sign-in expired. Run the sign-in cell again."
    if status == 403:
        return (f"YouTube said no ({reason or 'forbidden'}). Usually the video is not on the channel you "
                "signed in with, or a permission box was not ticked at sign-in.")
    if status == 404:
        return f"Not found ({reason or 'notFound'}): {message}."
    return f"YouTube API error {status} ({reason}): {message[:160]}"


# ------------------------------------------------------------------ reads

def my_channel(youtube) -> dict:
    response = youtube.channels().list(part="snippet", mine=True).execute()
    items = response.get("items") or []
    if not items:
        raise ClipperError("This Google account has no YouTube channel. Sign in with the account that owns your channel.")
    return {"id": items[0]["id"], "title": items[0]["snippet"].get("title", "")}


def video_details(youtube, video_id: str) -> dict:
    response = youtube.videos().list(part="snippet,contentDetails,liveStreamingDetails", id=video_id).execute()
    items = response.get("items") or []
    if not items:
        raise ClipperError(f"Video {video_id} was not found (deleted, or a typo in the link).")
    item = items[0]
    snippet = item.get("snippet") or {}
    live = item.get("liveStreamingDetails") or {}
    return {
        "id": video_id,
        "title": snippet.get("title", ""),
        "channel_id": snippet.get("channelId", ""),
        "published_at": snippet.get("publishedAt"),
        "language": snippet.get("defaultAudioLanguage") or snippet.get("defaultLanguage") or "",
        "live_now": snippet.get("liveBroadcastContent") == "live",
        "duration": parse_iso_duration((item.get("contentDetails") or {}).get("duration")),
        "actual_start": live.get("actualStartTime"),
        "actual_end": live.get("actualEndTime"),
        "live_chat_id": live.get("activeLiveChatId"),
    }


def list_caption_tracks(youtube, video_id: str) -> list[dict]:
    response = youtube.captions().list(part="snippet", videoId=video_id).execute()
    tracks = []
    for item in response.get("items") or []:
        snippet = item.get("snippet") or {}
        tracks.append({
            "id": item.get("id"),
            "language": snippet.get("language", ""),
            "kind": snippet.get("trackKind", "standard"),
            "name": snippet.get("name", ""),
            "status": snippet.get("status", ""),
            "is_draft": bool(snippet.get("isDraft")),
        })
    return tracks


def choose_track(tracks: list[dict], language: str = "") -> dict | None:
    """Prefer a finished track in the stream's language; your own captions over automatic ones."""
    usable = [t for t in tracks if t.get("id") and not t.get("is_draft") and t.get("status") in ("serving", "")]
    if not usable:
        return None
    lang = (language or "").lower().split("-")[0]

    def rank(track):
        same_lang = bool(lang) and track["language"].lower().split("-")[0] == lang
        return (0 if same_lang else 1, 1 if track["kind"] == "ASR" else 0)

    return sorted(usable, key=rank)[0]


def download_captions(youtube, track_id: str) -> str:
    data = youtube.captions().download(id=track_id, tfmt="srt").execute()
    if isinstance(data, bytes):
        return data.decode("utf-8", "replace")
    return str(data)


def _dates(details: dict) -> tuple[str, str]:
    published = parse_rfc3339(details.get("actual_start") or details.get("published_at"))
    start = (published or datetime(2005, 4, 23, tzinfo=timezone.utc)).date().isoformat()
    end = datetime.now(timezone.utc).date().isoformat()
    if end < start:
        end = start
    return start, end


def retention_rows(analytics, details: dict) -> list:
    """[[elapsedVideoTimeRatio, audienceWatchRatio], ...] (YouTube returns up to 100 rows)."""
    start, end = _dates(details)
    response = analytics.reports().query(
        ids="channel==MINE", startDate=start, endDate=end,
        metrics="audienceWatchRatio", dimensions="elapsedVideoTimeRatio",
        filters=f"video=={details['id']}", sort="elapsedVideoTimeRatio",
    ).execute()
    return response.get("rows") or []


def live_viewer_rows(analytics, details: dict) -> list:
    """[[livestreamPosition (minute), peakConcurrentViewers], ...] for a past live stream."""
    start, end = _dates(details)
    response = analytics.reports().query(
        ids="channel==MINE", startDate=start, endDate=end,
        metrics="peakConcurrentViewers", dimensions="livestreamPosition",
        filters=f"video=={details['id']}", sort="livestreamPosition",
    ).execute()
    return response.get("rows") or []


# ------------------------------------------------------------------ live chat recorder

PAID_TYPES = {"superChatEvent", "superStickerEvent"}


def record_live_chat(youtube, video_id: str, out_path: str | Path, max_hours: float = 6.0,
                     min_interval: float = 10.0, max_units: int = 8000, log=print) -> int:
    """Save the chat of a stream that is LIVE NOW to `out_path` (one JSON line per message).

    Each request costs 5 quota units; with a 10 s interval a 3-hour stream costs ~5,400 of the
    10,000 daily units. Stops when the stream ends, after `max_hours`, or at `max_units`.
    Returns the number of messages saved. Safe to stop with the Colab stop button: what was
    saved so far stays in the file.
    """
    from googleapiclient.errors import HttpError

    details = video_details(youtube, video_id)
    chat_id = details.get("live_chat_id")
    if not chat_id:
        raise ClipperError("This video has no active live chat. Start this cell while the stream is LIVE "
                           "(after the stream, use the chat replay option instead).")
    started = parse_rfc3339(details.get("actual_start")) or datetime.now(timezone.utc)
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    seen: set[str] = set()
    saved, units, token = 0, 0, None
    deadline = time.time() + max_hours * 3600
    with open(out, "a", encoding="utf-8") as handle:
        while time.time() < deadline and units + 5 <= max_units:
            try:
                kwargs = {"liveChatId": chat_id, "part": "snippet", "maxResults": 2000}
                if token:
                    kwargs["pageToken"] = token
                response = youtube.liveChatMessages().list(**kwargs).execute()
                units += 5
            except HttpError as exc:
                text = str(exc)
                if "liveChatEnded" in text or "liveChatNotFound" in text or "liveChatDisabled" in text:
                    log("The live chat has ended. Recording finished.")
                    break
                log("Chat request failed: " + explain_http_error(exc))
                if getattr(getattr(exc, "resp", None), "status", None) in (401, 403):
                    break
                time.sleep(30)
                continue
            for item in response.get("items") or []:
                ident = item.get("id")
                if ident in seen:
                    continue
                seen.add(ident)
                snippet = item.get("snippet") or {}
                published = parse_rfc3339(snippet.get("publishedAt"))
                if not published:
                    continue
                line = {"t": round((published - started).total_seconds(), 2),
                        "text": snippet.get("displayMessage") or "",
                        "paid": snippet.get("type") in PAID_TYPES}
                handle.write(json.dumps(line, ensure_ascii=False) + "\n")
                saved += 1
            handle.flush()
            token = response.get("nextPageToken") or token
            if response.get("offlineAt"):
                log("The stream went offline. Recording finished.")
                break
            wait = max(min_interval, (response.get("pollingIntervalMillis") or 0) / 1000.0)
            log(f"  {saved} messages saved, about {units} quota units used")
            time.sleep(wait)
    return saved
