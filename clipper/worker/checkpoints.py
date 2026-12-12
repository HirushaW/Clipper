"""Turns the engine's progress messages into checkpoints the website can draw live.

The engine only says things like "Cutting clip 2 of 7: captions" with a fraction. This reads those
messages and keeps two things up to date: the list of big steps (reading, sound, scoring, ...) and
one row per clip with its own small steps (download, captions, render, save).
"""

from __future__ import annotations

import re

STEPS = [
    ("read", "Reading the video"),
    ("signals", "Chat, replays and captions"),
    ("sound", "Listening to the sound"),
    ("score", "Scoring every second"),
    ("titles", "Writing titles"),
    ("clips", "Cutting the clips"),
]
CLIP_STAGES = ["download", "captions", "render", "save"]

_CLIP = re.compile(r"^(?:Cutting|Saving) clip (\d+) of (\d+)(?:: (.*))?$")
_MOMENT = re.compile(r"listening to moment (\d+) of (\d+)")

# the engine's clip loop starts at 55 % and spends 43 % of the job on the clips
CLIPS_FROM, CLIPS_SPAN = 0.55, 0.43


class Tracker:
    def __init__(self, use_audio: bool = True, llm: str = "none") -> None:
        self.skipped = set()
        if not use_audio:
            self.skipped.add("sound")
        if llm == "none":
            self.skipped.add("titles")
        self.current = -1          # index into STEPS
        self.detail = ""
        self.finished = False
        self.ended = ""            # "failed" or "stopped" when the job ended early
        self.total = 0
        self.planned: list[dict] = []
        self.clip_number = 0
        self.clip_stage = ""
        self.clip_pct = 0.0

    # ------------------------------------------------------------ input
    def plan(self, planned: list[dict]) -> None:
        """The moments that were chosen, before any cutting starts."""
        self.planned = [{"start": p.get("start"), "end": p.get("end")} for p in planned]
        self.total = max(self.total, len(self.planned))

    def feed(self, fraction: float, message: str) -> None:
        if message.startswith("Done"):
            self.finished = True
            self.current = len(STEPS) - 1
            self.clip_number = self.total or self.clip_number
            return
        match = _CLIP.match(message)
        if match:
            self.current = self._index("clips")
            self.clip_number, self.total = int(match.group(1)), int(match.group(2))
            what = (match.group(3) or "").lower()
            if message.startswith("Saving"):
                self.clip_stage = "save"
            elif what.startswith("downloading"):
                self.clip_stage = "download"
            elif what.startswith("captions"):
                self.clip_stage = "captions"
            else:
                self.clip_stage = "render"
            span = CLIPS_SPAN / max(1, self.total)
            base = CLIPS_FROM + span * (self.clip_number - 1)
            self.clip_pct = round(max(0.0, min(1.0, (fraction - base) / span)), 2)
            self.detail = ""
            return
        key = None
        self.detail = ""
        if message.startswith("Reading the video"):
            key = "read"
        elif "reading chat" in message:
            key = "signals"
        elif "downloading the sound" in message:
            key, self.detail = "sound", "downloading"
        elif "measuring loudness" in message:
            key, self.detail = "sound", "measuring"
        elif "scoring every second" in message:
            key = "score"
        elif _MOMENT.search(message):
            key = "score"
            found = _MOMENT.search(message)
            self.detail = f"moment {found.group(1)} of {found.group(2)}"
        elif message.startswith("Writing titles"):
            key = "titles"
        elif message.startswith("Saving the clip"):
            key = "clips"
            self.total, self.clip_number, self.clip_stage = 1, 1, "save"
        if key is not None:
            self.current = max(self.current, self._index(key))

    def fail(self) -> None:
        self.ended = "failed"

    def stop(self) -> None:
        self.ended = "stopped"

    @staticmethod
    def _index(key: str) -> int:
        return [k for k, _ in STEPS].index(key)

    # ------------------------------------------------------------ output
    def signature(self) -> tuple:
        """Changes whenever something worth sending changed (not on every percent)."""
        return (self.current, self.detail, self.clip_number, self.clip_stage, self.finished)

    def snapshot(self) -> dict:
        steps = []
        for index, (key, label) in enumerate(STEPS):
            if self.finished or index < self.current:
                state = "skipped" if key in self.skipped else "done"
            elif index == self.current:
                state = self.ended or "running"
            else:
                state = "skipped" if key in self.skipped and self.current > index else "waiting"
            step = {"key": key, "label": label, "state": state}
            if state == "running" and self.detail:
                step["detail"] = self.detail
            if key == "clips" and self.total and state != "waiting":
                step["detail"] = f"clip {min(self.clip_number, self.total)} of {self.total}" if not self.finished else f"{self.total} clips"
            steps.append(step)
        clips = []
        for number in range(1, max(self.total, len(self.planned)) + 1):
            item: dict = {"n": number}
            if number - 1 < len(self.planned):
                item.update(self.planned[number - 1])
            if self.finished or number < self.clip_number:
                item["state"] = "done"
            elif number == self.clip_number:
                item.update(state=self.ended or "running", stage=self.clip_stage, pct=self.clip_pct)
            else:
                item["state"] = "waiting"
            clips.append(item)
        return {"steps": steps, "clips": clips, "total": self.total or len(self.planned),
                "current": self.clip_number}
