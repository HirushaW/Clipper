"""The laptop worker with a stand-in database: job flow, progress, cancel, recut and the bin."""

import json
from pathlib import Path

import pytest

from clipper.worker import main as worker_main
from clipper.worker.api import Api, ApiError, NotPaired


class FakeApi:
    def __init__(self, jobs=()):
        self.jobs = list(jobs)
        self.calls = []
        self.clips = []
        self.trash = []
        self.cancel_after = None

    def claim(self):
        return self.jobs.pop(0) if self.jobs else None

    def update(self, job_id, **fields):
        self.calls.append(("update", job_id, fields))
        updates = len([c for c in self.calls if c[0] == "update"])
        return self.cancel_after is not None and updates >= self.cancel_after

    def add_clip(self, job_id, clip):
        self.clips.append((job_id, clip))
        return f"clip{len(self.clips)}"

    def finish(self, job_id, status, error=None, **fields):
        self.calls.append(("finish", job_id, status, error, fields))

    def trash_list(self):
        return self.trash

    def mark_trashed(self, clip_id):
        self.calls.append(("trashed", clip_id))

    def heartbeat(self, status):
        return {}


def make_worker(api, tmp_path):
    config = {"name": "Test", "save_mode": "folder", "folder": str(tmp_path / "MyDrive"),
              "work_dir": str(tmp_path / "work")}
    (tmp_path / "MyDrive").mkdir()
    return worker_main.Worker(api, config)


def job(source, **settings):
    return {"id": "11111111-2222", "kind": "clips", "source": str(source), "llm_provider": "none",
            "settings": {"clips": 1, "min_len": 8, "max_len": 12, "captions": False, **settings}}


def test_job_makes_clips_reports_progress_and_cleans_up(sample_video, tmp_path):
    api = FakeApi()
    worker = make_worker(api, tmp_path)
    worker.run_job(job(sample_video, device="cuda", unknown_key=1))   # unknown/unsafe keys are ignored
    finish = [c for c in api.calls if c[0] == "finish"][0]
    assert finish[2] == "done" and finish[4]["message"] == "1 clip ready", finish
    assert finish[4]["moment_map"]["signals"]["audio"]
    stages = [c[2].get("stage") for c in api.calls if c[0] == "update" and c[2].get("stage")]
    assert stages[0] == "Reading the video" and "Cutting" in stages and "Saving to Drive" in stages
    assert any(c[2].get("video", {}).get("title") == "sample" for c in api.calls if c[0] == "update")
    boards = [c[2]["checkpoints"] for c in api.calls if c[0] == "update" and "checkpoints" in c[2]]
    assert boards[0]["steps"][0]["state"] == "running"                    # live checkpoints while it works
    assert any(b["clips"] and b["clips"][0]["state"] == "running" for b in boards)
    final = finish[4]["checkpoints"]
    assert {s["state"] for s in final["steps"]} <= {"done", "skipped"} and final["clips"][0]["state"] == "done"
    (job_id, clip), = api.clips
    assert clip["number"] == 1 and Path(clip["saved_path"]).is_file() and clip["reasons"]
    assert not any((tmp_path / "work").iterdir())          # work folder removed after saving
    folder = Path(clip["saved_path"]).parent
    assert (folder / "clips.json").is_file()


def test_whose_note_is_plain():
    from clipper.worker.main import Worker
    assert "someone else's video" in Worker.whose_note("other", {})[0]
    assert "own video" in Worker.whose_note("own", {"signals_used": {"chat": 0.3}})[0]
    assert Worker.whose_note("own", {"signals_used": {"retention": 0.3}}) == []
    assert Worker.whose_note(None, {}) == []


def test_cancel_from_the_website(sample_video, tmp_path):
    api = FakeApi()
    api.cancel_after = 1
    worker = make_worker(api, tmp_path)
    worker.run_job(job(sample_video))
    assert [c for c in api.calls if c[0] == "finish"][0][2] == "cancelled"


def test_bad_link_fails_with_plain_words(tmp_path):
    api = FakeApi()
    make_worker(api, tmp_path).run_job(job(tmp_path / "nope.mp4"))
    finish = [c for c in api.calls if c[0] == "finish"][0]
    assert finish[2] == "failed" and "not found" in finish[3]


def test_drive_mode_without_login_fails_clearly(sample_video, tmp_path, monkeypatch):
    api = FakeApi()
    worker = make_worker(api, tmp_path)
    worker.config["save_mode"] = "drive"
    monkeypatch.setattr(worker_main.drive, "status",
                        lambda: {"mode": "api", "connected": False, "message": "Google Drive isn't connected yet."})
    worker.run_job(job(sample_video))
    finish = [c for c in api.calls if c[0] == "finish"][0]
    assert finish[2] == "failed" and finish[3].startswith("Google Drive needs reconnecting")


def test_recut_job(sample_video, tmp_path):
    api = FakeApi()
    worker = make_worker(api, tmp_path)
    recut_job = job(sample_video, start=20, end=31)
    recut_job.update(kind="recut", parent={"number": 3, "start_s": 22, "end_s": 33, "title": "Old title",
                                           "reasons": ["loud moment"]})
    worker.run_job(recut_job)
    (job_id, clip), = api.clips
    assert clip["number"] == 3 and clip["start"] == 20 and clip["end"] == 31 and clip["title"] == "Old title"
    assert [c for c in api.calls if c[0] == "finish"][0][2] == "done"


def test_trash_in_folder_mode(tmp_path):
    api = FakeApi()
    worker = make_worker(api, tmp_path)
    clip = tmp_path / "MyDrive" / "clip.mp4"
    clip.write_bytes(b"x")
    api.trash = [{"id": "c1", "drive_file_id": None, "saved_path": str(clip)}]
    worker.process_trash()
    assert not clip.exists() and ("trashed", "c1") in api.calls


def test_settings_from_job_whitelist():
    settings = worker_main.settings_from_job(
        {"source": "x", "llm_provider": "groq", "llm_key": "k", "settings": {"clips": 3, "cookies": "/etc/passwd"}},
        {"work_dir": "/tmp/w"})
    assert settings.clips == 3 and settings.cookies is None and settings.llm == "groq" and settings.llm_key == "k"
    assert worker_main.stage_of("Cutting clip 1 of 2: captions") == "Cutting"


class FakeResponse:
    def __init__(self, status, body):
        self.status_code, self._body = status, body
        self.content = json.dumps(body).encode() if body is not None else b""
        self.text = json.dumps(body)

    def json(self):
        return self._body


class FakeSession:
    def __init__(self, responses):
        self.responses, self.requests = list(responses), []

    def post(self, url, headers, data, timeout):
        self.requests.append((url, headers, json.loads(data)))
        return self.responses.pop(0)


def test_api_calls_and_errors():
    session = FakeSession([FakeResponse(200, "tok"), FakeResponse(200, None),
                           FakeResponse(400, {"message": "This laptop is not paired (or was removed)."}),
                           FakeResponse(400, {"message": "That pairing code is wrong"})])
    api = Api("https://x.supabase.co/", "pk", session=session)
    assert api.pair("ABC123", "Laptop") == "tok"
    assert api.claim() is None
    url, headers, body = session.requests[1]
    assert url == "https://x.supabase.co/rest/v1/rpc/worker_claim_job" and body == {"p_token": "tok"}
    assert headers["apikey"] == "pk"
    with pytest.raises(NotPaired):
        api.claim()
    with pytest.raises(ApiError, match="pairing code"):
        api.pair("x", "y")
