"""The YouTube path with a stand-in yt-dlp: probe without download, audio only, clip sections, Drive."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from clipper import drive
from clipper.config import Settings
from clipper.pipeline import make_clips
from clipper.probe import ProbeError, probe
from tests_helpers import chat_line, probe as ffprobe_json

VTT = """WEBVTT

00:00:01.000 --> 00:00:04.000
welcome back everyone

00:00:29.000 --> 00:00:33.000
no<00:00:29.500><c> way</c><00:00:30.000><c> that</c><00:00:30.400><c> is</c><00:00:30.800><c> insane</c><00:00:31.500><c> hahaha!</c>

00:00:33.500 --> 00:00:36.000
did you see that
"""


class FakeYDL:
    calls = []
    sample = None
    fail_chat = False
    meta_extra = {}

    def __init__(self, options):
        self.options = options

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def extract_info(self, url, download=False):
        assert not download
        meta = {"id": "abc123", "title": "My stream", "duration": 40, "webpage_url": url,
                "channel": "Someone", "live_status": "was_live", "language": "en",
                "formats": [{"format_id": "249", "acodec": "opus", "vcodec": "none"}],
                "heatmap": [{"start_time": i * 4.0, "end_time": (i + 1) * 4.0, "value": 1.0 if i == 7 else 0.2}
                            for i in range(10)],
                "subtitles": {"live_chat": [{"ext": "json"}]},
                "automatic_captions": {"en-orig": [{"ext": "vtt"}], "fr": [{"ext": "vtt"}]}}
        meta.update(FakeYDL.meta_extra)
        return meta

    def _out(self, ext):
        template = self.options["outtmpl"]["default"]
        return Path(template.replace("%(id)s", "abc123").replace("%(ext)s", ext))

    def download(self, urls):
        options = self.options
        FakeYDL.calls.append(dict(options))
        if options.get("writesubtitles") and options.get("subtitleslangs") == ["live_chat"]:
            if FakeYDL.fail_chat:
                import yt_dlp
                raise yt_dlp.utils.DownloadError("Unable to download video subtitles for 'live_chat': HTTP 403")
            lines = [chat_line(t + 0.5, "hi") for t in range(0, 40)]
            lines += [chat_line(31 + i * 0.05, "LOL no way 😂") for i in range(40)]
            self._out("live_chat.json").write_text("\n".join(lines), encoding="utf-8")
        elif options.get("writeautomaticsub"):
            self._out(f"{options['subtitleslangs'][0]}.vtt").write_text(VTT, encoding="utf-8")
        elif options.get("download_ranges"):
            assert options.get("force_keyframes_at_cuts") is False
            (start, end), = [(r["start_time"], r["end_time"]) for r in options["download_ranges"]({}, None)]
            FakeYDL.sections.append((start, end))
            start = max(0.0, start - 2.0)        # like a stream copy: starts at the keyframe before
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", str(start), "-i", str(FakeYDL.sample),
                            "-t", str(end - start), "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
                            str(self._out("mp4"))], check=True)
        elif str(options.get("format", "")).startswith("wa"):
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(FakeYDL.sample), "-vn", "-c:a", "aac",
                            str(self._out("m4a"))], check=True)
        else:
            raise AssertionError(f"unexpected download: {options}")


@pytest.fixture
def fake_ydl(sample_video, monkeypatch):
    import yt_dlp
    FakeYDL.calls, FakeYDL.sample, FakeYDL.fail_chat, FakeYDL.meta_extra = [], sample_video, False, {}
    FakeYDL.sections = []
    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    return FakeYDL


URL = "https://www.youtube.com/watch?v=abc123"


def test_probe_reads_text_only(fake_ydl, tmp_path):
    info = probe(URL, Settings(), tmp_path)
    assert info["kind"] == "youtube" and info["title"] == "My stream" and info["heatmap"]
    assert len(info["messages"]) == 80 and info["cues"][1]["text"].startswith("no way")
    assert all(c.get("skip_download") for c in fake_ydl.calls)          # never the video
    assert info["thumbnail"].endswith("/abc123/hqdefault.jpg")
    assert [w["word"] for w in info["words"]][:3] == ["no", "way", "that"]


def test_chat_failure_is_not_fatal(fake_ydl, tmp_path):
    fake_ydl.fail_chat = True
    info = probe(URL, Settings(), tmp_path)
    assert info["messages"] == [] and info["cues"]


def test_live_and_bot_check_are_explained(fake_ydl, tmp_path, monkeypatch):
    fake_ydl.meta_extra = {"is_live": True}
    with pytest.raises(ProbeError, match="still live"):
        probe(URL, Settings(), tmp_path)

    def blocked(self, url, download=False):
        import yt_dlp
        raise yt_dlp.utils.DownloadError("ERROR: [youtube] abc123: Sign in to confirm you're not a bot")
    monkeypatch.setattr(FakeYDL, "extract_info", blocked)
    with pytest.raises(ProbeError, match="limiting this laptop"):
        probe(URL, Settings(), tmp_path)


def test_hidden_bot_check_is_explained(fake_ydl, tmp_path, monkeypatch):
    """With ignore_no_formats_error yt-dlp returns no formats and no length instead of the bot error."""
    def half_blocked(self, url, download=False):
        if self.options.get("ignore_no_formats_error"):
            return {"id": "abc123", "title": "My stream", "webpage_url": url, "formats": []}
        import yt_dlp
        raise yt_dlp.utils.DownloadError("ERROR: [youtube] abc123: Sign in to confirm you're not a bot")
    monkeypatch.setattr(FakeYDL, "extract_info", half_blocked)
    with pytest.raises(ProbeError, match="limiting this laptop"):
        probe(URL, Settings(), tmp_path)


def test_winget_tool_folders_are_found(tmp_path, monkeypatch):
    from clipper.utils import add_tool_folders_to_path, find_tool_folders
    pkgs = tmp_path / "Microsoft" / "WinGet" / "Packages"
    ff = pkgs / "Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe" / "ffmpeg-9.1-full_build" / "bin"
    deno = pkgs / "DenoLand.Deno_Microsoft.Winget.Source_8wekyb3d8bbwe"
    ff.mkdir(parents=True)
    deno.mkdir(parents=True)
    (ff / "ffmpeg.exe").write_text("")
    (deno / "deno.exe").write_text("")
    assert find_tool_folders(str(tmp_path)) == [ff, deno]
    monkeypatch.setenv("PATH", "/usr/bin")
    assert add_tool_folders_to_path(str(tmp_path)) == [ff, deno]
    assert add_tool_folders_to_path(str(tmp_path)) == []          # not added twice


def test_whole_youtube_job_downloads_only_parts(fake_ydl, tmp_path):
    report = make_clips(Settings(source=URL, clips=2, min_len=8, max_len=12, min_gap=10, captions=True,
                                 out=str(tmp_path)))
    used = report["signals_used"]
    assert {"chat", "heatmap", "audio", "transcript"} <= set(used)
    sections = [c for c in fake_ydl.calls if c.get("download_ranges")]
    assert len(sections) == len(report["clips"]) >= 1
    best = max(report["clips"], key=lambda c: c["score"])
    assert best["start"] <= 31 <= best["end"]
    assert best["link"] == f"https://youtu.be/abc123?t={int(best['start'])}"
    assert best["captions_burned_in"]                    # words from YouTube's captions (no Whisper here)
    srt = Path(best["srt"]).read_text(encoding="utf-8")
    assert "insane" in srt
    # YouTube says 'insane' starts at 30.8 s, so in the clip it starts at 30.8 - clip start
    blocks = [b.splitlines() for b in srt.strip().split("\n\n")]
    timing = next(b[1] for b in blocks if any("insane" in line for line in b[2:]))
    h, m, rest = timing.split(" --> ")[0].split(":")
    shown = int(h) * 3600 + int(m) * 60 + float(rest.replace(",", "."))
    assert shown <= 30.8 - best["start"] + 0.05 and shown >= 30.8 - best["start"] - 2.0
    for clip in report["clips"]:
        info = ffprobe_json(clip["path"])
        assert (info["width"], info["height"]) == (1080, 1920) and 8 <= info["duration"] <= 12.6
    folder = Path(report["workdir"])
    assert not list(folder.glob("part_*")) and not list(folder.glob("audio.*"))   # big files removed


class FakeDrive:
    """Just enough of the Drive v3 files() API."""

    def __init__(self):
        self.items, self.updates = [], []

    def files(self):
        return self

    def list(self, q, **kwargs):
        name = q.split("name = '")[1].split("' and")[0]
        found = [i for i in self.items if i["name"] == name and i["mime"] == drive.FOLDER_MIME]
        return _Exec({"files": found[:1]})

    def create(self, body, media_body=None, fields=None):
        item = {"id": f"id{len(self.items)}", "name": body["name"], "mime": body.get("mimeType"),
                "parents": body.get("parents"), "webViewLink": f"https://drive/{len(self.items)}"}
        self.items.append(item)
        return _Exec(item, resumable=media_body is not None)

    def update(self, fileId, body):
        self.updates.append((fileId, body))
        return _Exec({})


class _Exec:
    def __init__(self, value, resumable=False):
        self.value, self.resumable = value, resumable

    def execute(self):
        return self.value

    def next_chunk(self, num_retries=0):
        return None, self.value


def test_drive_saver_makes_folders_once_and_links(tmp_path, monkeypatch):
    clip = tmp_path / "clip_01.mp4"
    clip.write_bytes(b"x")
    srt = tmp_path / "clip_01.srt"
    srt.write_text("1\n", encoding="utf-8")
    monkeypatch.setattr("googleapiclient.http.MediaFileUpload", lambda *a, **k: object())
    fake = FakeDrive()
    saver = drive.DriveSaver("My: stream/1", service=fake)
    first = saver({"path": str(clip), "srt": str(srt)})
    second = saver({"path": str(clip), "srt": None})
    folders = [i for i in fake.items if i["mime"] == drive.FOLDER_MIME]
    assert [f["name"] for f in folders][0] == "Clipper" and folders[1]["name"].endswith("My stream 1")
    assert len(folders) == 2 and first["drive_folder_id"] == second["drive_folder_id"] == folders[1]["id"]
    assert first["drive_link"].startswith("https://drive/") and "drive_srt_id" in first
    saver.trash(first["drive_file_id"])
    assert fake.updates == [(first["drive_file_id"], {"trashed": True})]


def test_folder_saver(tmp_path):
    clip = tmp_path / "clip_01.mp4"
    clip.write_bytes(b"x")
    saver = drive.FolderSaver("Stream", tmp_path / "MyDrive")
    out = saver({"path": str(clip), "srt": None})
    assert Path(out["saved_path"]).is_file() and "Clipper" in out["saved_path"]


def test_drive_status_without_login(tmp_path):
    result = drive.status(tmp_path / "none.json")
    assert result["connected"] is False and "drive-login" in result["message"]


def test_section_offset_when_copy_starts_early(fake_ydl, tmp_path):
    from clipper.media import download_section
    path, offset = download_section(URL, 20.0, 30.0, Settings(), tmp_path, "part")
    assert path.is_file() and abs(offset - 2.0) < 0.3       # file starts 2 s early
    path, offset = download_section(URL, 1.0, 10.0, Settings(), tmp_path, "part")
    assert offset <= 1.0                                     # never before the start of the video
