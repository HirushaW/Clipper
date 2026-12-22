"""Save finished clips to Google Drive.

Two ways:
- DriveSaver: the Drive API with the smallest permission, drive.file (Clipper can only see the
  files it created). Gives a link per clip. Needs a one-time Google sign-in on this computer.
- FolderSaver: copy into a folder, e.g. the "Google Drive for desktop" folder G:\\My Drive.
  No sign-in; Drive's own app uploads the files.
"""

from __future__ import annotations

import datetime as _dt
import json
import re
import shutil
from pathlib import Path

from .utils import log

SCOPES = ["https://www.googleapis.com/auth/drive.file"]
ROOT_FOLDER = "Clipper"
FOLDER_MIME = "application/vnd.google-apps.folder"
HOME = Path.home() / ".clipper"
CLIENT_FILE = HOME / "drive_client.json"
TOKEN_FILE = HOME / "drive_token.json"


class DriveAuthError(RuntimeError):
    """The Google sign-in is missing or expired: run `clipper drive-login` again."""


def folder_name(title: str, when: _dt.date | None = None) -> str:
    when = when or _dt.date.today()
    clean = re.sub(r"[\\/:*?\"<>|\x00-\x1f]+", " ", title or "Video").strip()
    clean = re.sub(r"\s+", " ", clean)[:80].strip() or "Video"
    return f"{when.isoformat()} {clean}"


def _write_private(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass


def login(client_file: str | Path = CLIENT_FILE, token_file: str | Path = TOKEN_FILE,
          timeout: int | None = None) -> dict:
    """Open the browser for Google sign-in (drive.file only) and store the token on this computer.

    `timeout`: give up after this many seconds without an answer (default: wait forever)."""
    from google_auth_oauthlib.flow import InstalledAppFlow

    client_file = Path(client_file)
    if not client_file.is_file():
        raise DriveAuthError(
            f"The Google client file is missing: {client_file}. Download it from Google Cloud "
            "(Clipper Drive project > Clients > Download JSON) and save it there. See docs/SETUP.md.")
    flow = InstalledAppFlow.from_client_secrets_file(str(client_file), SCOPES)
    creds = flow.run_local_server(port=0, open_browser=True, prompt="consent",
                                  timeout_seconds=timeout,
                                  success_message="Clipper is connected to Google Drive. You can close this tab.")
    _write_private(Path(token_file), creds.to_json())
    return status(token_file)


def load_credentials(token_file: str | Path = TOKEN_FILE):
    from google.auth.exceptions import RefreshError
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    token_file = Path(token_file)
    if not token_file.is_file():
        raise DriveAuthError("Google Drive isn't connected yet. Press Connect Google Drive in the Clipper window "
                             "(or run: clipper drive-login)")
    creds = Credentials.from_authorized_user_file(str(token_file), SCOPES)
    if not creds.valid:
        if not creds.refresh_token:
            raise DriveAuthError("Google Drive sign-in has no refresh token. Run: clipper drive-login")
        try:
            creds.refresh(Request())
        except RefreshError as exc:
            raise DriveAuthError("Google Drive sign-in expired (Google ends it after 7 days while the app is "
                                 "in Testing). Press Connect Google Drive in the Clipper window, or close Clipper "
                                 "and open it again (or run: clipper drive-login).") from exc
        _write_private(token_file, creds.to_json())
    return creds


def status(token_file: str | Path = TOKEN_FILE) -> dict:
    """{'mode': 'api', 'connected': bool, 'message': str} without raising.

    'needs_login' is there when only a new Google sign-in helps (not when the internet is off)."""
    try:
        load_credentials(token_file)
        return {"mode": "api", "connected": True, "message": "Connected"}
    except DriveAuthError as exc:
        return {"mode": "api", "connected": False, "needs_login": True, "message": str(exc)}
    except Exception as exc:  # network down etc.
        return {"mode": "api", "connected": False, "message": f"Couldn't check Drive: {exc}"}


class DriveSaver:
    """Uploads clips to My Drive/Clipper/<date> <title>/ and returns links."""

    def __init__(self, title: str, token_file: str | Path = TOKEN_FILE, service=None):
        self.title = title
        self.token_file = Path(token_file)
        self._service = service
        self.folder_id: str | None = None
        self.folder_link: str | None = None

    @property
    def service(self):
        if self._service is None:
            from googleapiclient.discovery import build
            self._service = build("drive", "v3", credentials=load_credentials(self.token_file), cache_discovery=False)
        return self._service

    def _find_or_create_folder(self, name: str, parent: str | None) -> dict:
        escaped = name.replace("\\", "\\\\").replace("'", "\\'")
        query = f"name = '{escaped}' and mimeType = '{FOLDER_MIME}' and trashed = false"
        if parent:
            query += f" and '{parent}' in parents"
        found = self.service.files().list(q=query, spaces="drive", fields="files(id, webViewLink)",
                                          pageSize=1).execute().get("files", [])
        if found:
            return found[0]
        body = {"name": name, "mimeType": FOLDER_MIME}
        if parent:
            body["parents"] = [parent]
        return self.service.files().create(body=body, fields="id, webViewLink").execute()

    def ensure_folder(self) -> str:
        if not self.folder_id:
            root = self._find_or_create_folder(ROOT_FOLDER, None)
            folder = self._find_or_create_folder(folder_name(self.title), root["id"])
            self.folder_id, self.folder_link = folder["id"], folder.get("webViewLink")
        return self.folder_id

    def upload(self, path: str | Path, mime: str) -> dict:
        from googleapiclient.http import MediaFileUpload

        path = Path(path)
        media = MediaFileUpload(str(path), mimetype=mime, resumable=True, chunksize=8 * 1024 * 1024)
        request = self.service.files().create(body={"name": path.name, "parents": [self.ensure_folder()]},
                                              media_body=media, fields="id, webViewLink")
        response = None
        while response is None:
            _status, response = request.next_chunk(num_retries=5)
        return response

    def __call__(self, clip: dict) -> dict:
        video = self.upload(clip["path"], "video/mp4")
        out = {"drive_file_id": video["id"], "drive_link": video.get("webViewLink"),
               "drive_folder_id": self.folder_id, "drive_folder_link": self.folder_link}
        if clip.get("srt"):
            try:
                out["drive_srt_id"] = self.upload(clip["srt"], "application/x-subrip")["id"]
            except Exception as exc:
                log.warning("Drive: captions file upload failed (%s)", exc)
        return out

    def save_report(self, report: dict) -> None:
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "clips.json"
            path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
            self.upload(path, "application/json")

    def trash(self, file_id: str) -> None:
        self.service.files().update(fileId=file_id, body={"trashed": True}).execute()


class FolderSaver:
    """Copies clips into <root>/Clipper/<date> <title>/ (e.g. the Google Drive for desktop folder)."""

    def __init__(self, title: str, root: str | Path):
        self.folder = Path(root).expanduser() / ROOT_FOLDER / folder_name(title)

    def __call__(self, clip: dict) -> dict:
        self.folder.mkdir(parents=True, exist_ok=True)
        target = self.folder / Path(clip["path"]).name
        shutil.copy2(clip["path"], target)
        if clip.get("srt"):
            shutil.copy2(clip["srt"], self.folder / Path(clip["srt"]).name)
        return {"saved_path": str(target), "drive_folder_link": None}

    def save_report(self, report: dict) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / "clips.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    def trash(self, saved_path: str) -> None:
        Path(saved_path).unlink(missing_ok=True)


def find_drive_desktop_folder() -> Path | None:
    """Best guess of the Google Drive for desktop 'My Drive' folder on Windows/macOS."""
    candidates = [Path(f"{letter}:/My Drive") for letter in "GHIJKLMNOPQRSTUVWXYZ"]
    candidates += list((Path.home() / "Library" / "CloudStorage").glob("GoogleDrive-*/My Drive"))
    candidates.append(Path.home() / "Google Drive" / "My Drive")
    for path in candidates:
        try:
            if path.is_dir():
                return path
        except OSError:
            continue
    return None
