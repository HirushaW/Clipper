"""Run with:  clipper worker   (the Clipper app does this for you, see clipper/app.py)

Every 20 seconds the laptop asks the database for a job. When it gets one it makes the clips,
saves them to Google Drive and reports progress, so the website can show it live. Every 30
seconds it also reports its load and whether Drive is connected.
"""

from __future__ import annotations

import dataclasses
import json
import os
import platform
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

from .. import drive
from ..config import Settings
from ..pipeline import Cancelled, clean_job, make_clips, recut
from ..probe import ProbeError
from ..utils import log, setup_logging
from .api import Api, ApiError, NotPaired
from .checkpoints import Tracker
from .system import snapshot

CONFIG_FILE = drive.HOME / "worker.json"
DEFAULTS_FILE = Path(__file__).with_name("defaults.json")
IDLE_POLL = 20          # seconds between "any job for me?" when idle (keeps free egress low)
HEARTBEAT = 30
TRASH_EVERY = 60
UPDATE_EVERY = 24 * 3600
PROGRESS_EVERY = 4
RESTART_CODE = 3        # the Clipper app restarts the worker when it exits with this
NOT_PAIRED_CODE = 2     # ... and asks for a new pairing code on this
JOB_LINE = "Job started"            # the app watches the log for these two
READY_LINE = "Waiting for videos"
JOB_KEYS = {f.name for f in dataclasses.fields(Settings)} - {"source", "out", "cookies", "cookies_from_browser",
                                                              "llm_key", "device"}
STAGES = (("Reading", "Reading the video"), ("Finding", "Finding moments"), ("Writing titles", "Finding moments"),
          ("Cutting", "Cutting"), ("Saving", "Saving to Drive"), ("Done", "Done"))


def load_config() -> dict:
    config = {}
    if DEFAULTS_FILE.is_file():
        config.update(json.loads(DEFAULTS_FILE.read_text(encoding="utf-8")))
    if CONFIG_FILE.is_file():
        config.update(json.loads(CONFIG_FILE.read_text(encoding="utf-8")))
    config.setdefault("supabase_url", os.environ.get("CLIPPER_SUPABASE_URL", ""))
    config.setdefault("supabase_key", os.environ.get("CLIPPER_SUPABASE_KEY", ""))
    config.setdefault("name", platform.node() or "Laptop")
    config.setdefault("save_mode", "drive")
    config.setdefault("work_dir", str(Path.home() / "Clipper" / "work"))
    return config


def save_config(config: dict) -> None:
    keep = {k: v for k, v in config.items() if k in ("supabase_url", "supabase_key", "token", "name", "save_mode",
                                                      "folder", "work_dir")}
    drive._write_private(CONFIG_FILE, json.dumps(keep, indent=2))


def stage_of(message: str) -> str:
    for prefix, stage in STAGES:
        if message.startswith(prefix):
            return stage
    return "Working"


def settings_from_job(job: dict, config: dict) -> Settings:
    wanted = {k: v for k, v in (job.get("settings") or {}).items() if k in JOB_KEYS}
    provider = wanted.get("llm") or job.get("llm_provider") or "none"
    if provider not in ("groq", "gemini"):
        provider = "none"
    return Settings(source=job["source"], out=config["work_dir"], **{**wanted, "llm": provider},
                    llm_key=job.get("llm_key") if provider != "none" else None)


class Worker:
    def __init__(self, api: Api, config: dict):
        self.api = api
        self.config = config
        self.job_id: str | None = None
        self.stage: str | None = None
        self.cancel = threading.Event()
        self.stop = threading.Event()
        self.unpaired = False
        self.drive_state = {"mode": config["save_mode"], "connected": None, "message": "Not checked yet"}
        self._drive_checked = 0.0

    # ------------------------------------------------------------ status
    def check_drive(self, force: bool = False) -> dict:
        if not force and time.time() - self._drive_checked < 600:
            return self.drive_state
        self._drive_checked = time.time()
        if self.config["save_mode"] == "folder":
            folder = Path(self.config.get("folder") or "")
            ok = folder.is_dir()
            self.drive_state = {"mode": "folder", "connected": ok,
                                "message": f"Saving into {folder}" if ok else f"Folder not found: {folder}"}
        else:
            self.drive_state = drive.status()
        return self.drive_state

    def heartbeat_loop(self) -> None:
        while not self.stop.is_set():
            try:
                reply = self.api.heartbeat(snapshot(Path(self.config["work_dir"]), self.check_drive(),
                                                    self.job_id, self.stage))
                if self.job_id and self.job_id in (reply.get("cancel") or []):
                    self.cancel.set()
            except NotPaired:
                log.error("This laptop was removed on the website. Pair it again.")
                self.unpaired = True
                self.stop.set()
            except Exception as exc:
                log.warning("Heartbeat failed: %s", exc)
            self.stop.wait(HEARTBEAT)

    # ------------------------------------------------------------ saving
    def make_saver(self, title: str):
        if self.config["save_mode"] == "folder":
            return drive.FolderSaver(title, self.config["folder"])
        return drive.DriveSaver(title)

    def process_trash(self) -> None:
        items = self.api.trash_list()
        if not items:
            return
        saver = None
        for item in items:
            try:
                if item.get("drive_file_id"):
                    saver = saver or drive.DriveSaver("trash")
                    saver.trash(item["drive_file_id"])
                elif item.get("saved_path"):
                    Path(item["saved_path"]).unlink(missing_ok=True)
                self.api.mark_trashed(item["id"])
                log.info("Moved a skipped clip to the Drive bin")
            except drive.DriveAuthError:
                return
            except Exception as exc:
                message = str(exc)
                if "404" in message or "notFound" in message:
                    self.api.mark_trashed(item["id"])   # already gone
                else:
                    log.warning("Couldn't move a skipped clip to the bin: %s", exc)

    @staticmethod
    def whose_note(whose: str | None, report: dict) -> list[str]:
        """Says plainly which signals a video of this kind can use (the report says which were used)."""
        if whose == "other":
            return ["This is someone else's video, so Clipper used only public signals: most replayed, chat, "
                    "captions and sound. Private audience-retention data belongs to the owner."]
        if whose == "own" and "retention" not in (report.get("signals_used") or {}):
            return ["Marked as your own video. Your private audience-retention graph isn't connected to the "
                    "laptop yet, so Clipper used the public signals."]
        return []

    # ------------------------------------------------------------ jobs
    def run_job(self, job: dict) -> None:
        job_id = job["id"]
        self.job_id, self.stage = job_id, "Starting"
        self.cancel.clear()
        last = {"time": 0.0, "stage": None, "sig": None}
        tracker = Tracker(use_audio=(job.get("settings") or {}).get("use_audio", True) is not False,
                          llm=(job.get("settings") or {}).get("llm") or job.get("llm_provider") or "none")
        log.info("%s: %s %s", JOB_LINE, job_id[:8], job["source"])

        def progress(fraction: float, message: str) -> None:
            stage = stage_of(message)
            tracker.feed(fraction, message)
            now = time.time()
            changed = tracker.signature() != last["sig"]
            if stage != last["stage"] or changed or now - last["time"] >= PROGRESS_EVERY or fraction >= 1.0:
                last.update(time=now, stage=stage, sig=tracker.signature())
                self.stage = stage
                try:
                    if self.api.update(job_id, progress=round(fraction, 3), stage=stage, message=message,
                                       checkpoints=tracker.snapshot()):
                        self.cancel.set()
                except ApiError as exc:
                    log.warning("Progress update failed: %s", exc)

        def on_event(name: str, data: dict) -> None:
            if name == "video":
                self.api.update(job_id, video=data)
            elif name == "moment_map":
                tracker.plan(data.get("planned") or [])
                self.api.update(job_id, moment_map=data["moment_map"], notes=data["notes"],
                                checkpoints=tracker.snapshot())

        holder: dict = {}

        def saver(clip: dict) -> dict:
            if "saver" not in holder:
                holder["saver"] = self.make_saver(clip.get("video_title") or "Clipper")
            extra = holder["saver"](clip) or {}
            payload = {**clip, **extra}
            self.api.add_clip(job_id, {k: payload.get(k) for k in (
                "number", "title", "reasons", "start", "end", "score", "transcript", "link",
                "drive_file_id", "drive_link", "saved_path")})
            if extra.get("drive_folder_link") and not holder.get("linked"):
                holder["linked"] = True
                self.api.update(job_id, drive_folder_link=extra["drive_folder_link"])
            return extra

        workdir = None
        try:
            settings = settings_from_job(job, self.config)
            if self.config["save_mode"] == "drive":
                state = self.check_drive(force=True)
                if not state["connected"]:
                    raise drive.DriveAuthError(state["message"])
            if job.get("kind") == "recut":
                parent = job.get("parent") or {}
                extra = job.get("settings") or {}
                clip = recut(settings, float(extra.get("start", parent.get("start_s", 0))),
                             float(extra.get("end", parent.get("end_s", 0))), int(parent.get("number") or 1),
                             saver=saver, progress=progress, title=parent.get("title"),
                             reasons=parent.get("reasons"))
                workdir = clip.get("workdir")
                self.api.finish(job_id, "done", message="Clip re-cut")
            else:
                report = make_clips(settings, progress=progress, should_cancel=self.cancel.is_set,
                                    saver=saver, on_event=on_event)
                workdir = report["workdir"]
                if holder.get("saver"):
                    try:
                        holder["saver"].save_report(report)
                    except Exception as exc:
                        log.warning("Couldn't save clips.json: %s", exc)
                count = len(report["clips"])
                notes = report["notes"] + self.whose_note((job.get("settings") or {}).get("whose"), report)
                self.api.finish(job_id, "done", message=f"{count} clip{'s' if count != 1 else ''} ready",
                                video=report["video"], moment_map=report["moment_map"], notes=notes,
                                checkpoints=tracker.snapshot())
        except Cancelled:
            tracker.stop()
            self.api.finish(job_id, "cancelled", message="Stopped", checkpoints=tracker.snapshot())
        except drive.DriveAuthError as exc:
            tracker.fail()
            self.api.finish(job_id, "failed", f"Google Drive needs reconnecting. {exc}", checkpoints=tracker.snapshot())
        except (ProbeError, ValueError) as exc:
            tracker.fail()
            self.api.finish(job_id, "failed", str(exc), checkpoints=tracker.snapshot())
        except Exception as exc:
            log.error("Job failed:\n%s", traceback.format_exc())
            tracker.fail()
            self.api.finish(job_id, "failed", f"Something went wrong on the laptop: {str(exc)[:400]}",
                            checkpoints=tracker.snapshot())
        finally:
            if workdir:
                clean_job(workdir)
            self.job_id, self.stage = None, None

    # ------------------------------------------------------------ main loop
    def run(self, once: bool = False) -> int:
        threading.Thread(target=self.heartbeat_loop, daemon=True).start()
        last_trash, started = 0.0, time.time()
        log.info("%s from the website as '%s'. Clipper works while this is running.", READY_LINE, self.config["name"])
        while not self.stop.is_set():
            try:
                if time.time() - last_trash >= TRASH_EVERY:
                    last_trash = time.time()
                    self.process_trash()
                job = self.api.claim()
            except NotPaired as exc:
                log.error("%s", exc)
                return NOT_PAIRED_CODE
            except ApiError as exc:
                log.warning("%s", exc)
                self.stop.wait(IDLE_POLL * 3)
                continue
            if job:
                self.run_job(job)
                if once:
                    break
                log.info(READY_LINE)
                continue
            if once:
                break
            if time.time() - started > UPDATE_EVERY and update_yt_dlp():
                return RESTART_CODE
            self.stop.wait(IDLE_POLL)
        self.stop.set()
        return NOT_PAIRED_CODE if self.unpaired else 0


def update_yt_dlp() -> bool:
    """pip install -U yt-dlp[default]; True if a new version was installed (the worker then restarts)."""
    try:
        import yt_dlp
        before = yt_dlp.version.__version__
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-U", "yt-dlp[default]"],
                       check=True, timeout=600)
        after = subprocess.run([sys.executable, "-c", "import yt_dlp; print(yt_dlp.version.__version__)"],
                               capture_output=True, text=True, timeout=60).stdout.strip()
        if after and after != before:
            log.info("yt-dlp updated %s -> %s, restarting", before, after)
            return True
    except Exception as exc:
        log.warning("yt-dlp update failed: %s", exc)
    return False


def stop_with_app() -> None:
    """The app holds our stdin open. When it closes, even after a crash, don't stay behind unseen."""
    sys.stdin.read()
    os._exit(0)


def run_worker(pair_code: str | None = None, once: bool = False, app: bool = False) -> int:
    """`app`: started by the Clipper app, which has already paired and signed in, so never ask here."""
    setup_logging()
    config = load_config()
    if app:
        if not config.get("token"):
            return NOT_PAIRED_CODE
        threading.Thread(target=stop_with_app, daemon=True).start()
        return Worker(Api(config["supabase_url"], config["supabase_key"], config["token"]), config).run(once=once)
    if not config["supabase_url"] or not config["supabase_key"]:
        print("First time setup: paste the two values from the website's Laptop page.")
        config["supabase_url"] = input("Project URL: ").strip()
        config["supabase_key"] = input("Public key: ").strip()
    api = Api(config["supabase_url"], config["supabase_key"], config.get("token"))
    if pair_code or not config.get("token"):
        code = pair_code or input("Pairing code from the website (Laptop > Add this laptop): ").strip()
        try:
            config["token"] = api.pair(code, config["name"])
        except ApiError as exc:
            print(f"Pairing failed: {exc}")
            return 2
        save_config(config)
        print("Paired. This laptop now shows on the website.")
    if config["save_mode"] == "drive" and not drive.TOKEN_FILE.is_file():
        print("Connect Google Drive: a browser window opens; sign in and allow Clipper.")
        try:
            drive.login()
        except Exception as exc:
            print(f"Google Drive isn't connected yet ({exc}). Clips will fail until you run: clipper drive-login")
    try:
        return Worker(api, config).run(once=once)
    except KeyboardInterrupt:
        print("Stopped.")
        return 0
