from clipper.worker.checkpoints import CLIPS_FROM, CLIPS_SPAN, Tracker


def states(snapshot):
    return {s["key"]: s["state"] for s in snapshot["steps"]}


def test_steps_follow_the_engine_messages():
    t = Tracker(use_audio=True, llm="none")
    assert states(t.snapshot())["read"] == "waiting"
    t.feed(0.02, "Reading the video")
    assert states(t.snapshot())["read"] == "running"
    t.feed(0.10, "Finding moments: reading chat, replays and captions")
    t.feed(0.14, "Finding moments: downloading the sound only")
    snap = t.snapshot()
    assert states(snap) == {"read": "done", "signals": "done", "sound": "running", "score": "waiting",
                            "titles": "waiting", "clips": "waiting"}
    assert snap["steps"][2]["detail"] == "downloading"
    t.feed(0.40, "Finding moments: listening to moment 3 of 12")
    snap = t.snapshot()
    assert states(snap)["sound"] == "done" and snap["steps"][3]["detail"] == "moment 3 of 12"
    t.feed(0.55, "Cutting clip 1 of 2: downloading 0:41 of video")
    assert states(t.snapshot())["titles"] == "skipped"       # no AI model chosen


def test_audio_off_marks_sound_skipped():
    t = Tracker(use_audio=False, llm="groq")
    t.feed(0.30, "Finding moments: scoring every second")
    assert states(t.snapshot())["sound"] == "skipped" and states(t.snapshot())["titles"] == "waiting"


def test_each_clip_has_its_own_progress():
    t = Tracker()
    t.plan([{"start": 100, "end": 140}, {"start": 500, "end": 545}, {"start": 900, "end": 930}])
    snap = t.snapshot()
    assert snap["total"] == 3 and [c["state"] for c in snap["clips"]] == ["waiting"] * 3
    span = CLIPS_SPAN / 3
    t.feed(CLIPS_FROM + span + span * 0.5, "Cutting clip 2 of 3: making the video")
    snap = t.snapshot()
    assert [c["state"] for c in snap["clips"]] == ["done", "running", "waiting"]
    second = snap["clips"][1]
    assert second["stage"] == "render" and second["pct"] == 0.5 and second["start"] == 500
    assert snap["steps"][-1]["detail"] == "clip 2 of 3" and snap["current"] == 2
    t.feed(CLIPS_FROM + span * 2 - 0.001, "Saving clip 2 of 3")
    assert t.snapshot()["clips"][1]["stage"] == "save"


def test_stage_names_from_messages():
    t = Tracker()
    for message, stage in [("Cutting clip 1 of 1: downloading 0:40 of video", "download"),
                           ("Cutting clip 1 of 1: captions", "captions"),
                           ("Cutting clip 1 of 1: making the video", "render")]:
        t.feed(0.6, message)
        assert t.snapshot()["clips"][0]["stage"] == stage


def test_signature_ignores_percent_only_changes():
    t = Tracker()
    t.feed(0.56, "Cutting clip 1 of 2: making the video")
    first = t.signature()
    t.feed(0.57, "Cutting clip 1 of 2: making the video")
    assert t.signature() == first
    t.feed(0.60, "Saving clip 1 of 2")
    assert t.signature() != first


def test_finished_failed_and_stopped():
    t = Tracker()
    t.plan([{"start": 1, "end": 2}])
    t.feed(0.6, "Cutting clip 1 of 1: captions")
    t.fail()
    snap = t.snapshot()
    assert states(snap)["clips"] == "failed" and snap["clips"][0]["state"] == "failed"
    done = Tracker(llm="groq")
    done.plan([{"start": 1, "end": 2}])
    done.feed(1.0, "Done: 1 clips")
    snap = done.snapshot()
    assert set(states(snap).values()) == {"done"} and snap["clips"][0]["state"] == "done"
    stopped = Tracker()
    stopped.feed(0.2, "Finding moments: downloading the sound only")
    stopped.stop()
    assert states(stopped.snapshot())["sound"] == "stopped"


def test_a_recut_has_one_clip():
    t = Tracker()
    t.feed(0.05, "Reading the video")
    t.feed(0.5, "Saving the clip")
    snap = t.snapshot()
    assert snap["total"] == 1 and snap["clips"][0]["stage"] == "save"
