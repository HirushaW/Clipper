"""The one-click app without its window: updates, pairing, Drive sign-in and the hidden worker."""

import subprocess
import sys
import threading
import time

import pytest

from clipper import app, drive
from clipper.worker import main as worker_main
from clipper.worker.api import Api, ApiError

PAIRED = {"token": "t", "save_mode": "drive", "supabase_url": "u", "supabase_key": "k", "name": "Test"}


@pytest.fixture
def runner(tmp_path, monkeypatch):
    monkeypatch.setattr(app.webbrowser, "open", lambda url: True)
    said, answers = [], []
    r = app.Runner(lambda state, text: said.append((state, text)), lambda q: answers.pop(0),
                   log_file=tmp_path / "clipper.log")
    r.said, r.answers = said, answers
    yield r
    r.stop()


def fake_worker(monkeypatch, *scripts):
    """Each start of the worker runs the next script; after the last one the app is asked to stop."""
    real, left = subprocess.Popen, list(scripts)

    def popen(cmd, **kwargs):
        return real([sys.executable, "-u", "-c", left.pop(0)], **kwargs)
    monkeypatch.setattr(app.subprocess, "Popen", popen)
    return left


def test_second_app_is_refused_until_the_first_closes(tmp_path):
    first = app.single_instance(tmp_path / "app.lock")
    assert first and app.single_instance(tmp_path / "app.lock") is None
    first.close()
    app.single_instance(tmp_path / "app.lock").close()


def test_failed_updates_do_not_stop_the_start(runner, monkeypatch):
    monkeypatch.setattr(app.shutil, "copyfile", lambda *a: pytest.fail("a failed install must be tried again"))
    monkeypatch.setattr(app.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(OSError("offline")))
    runner.update()
    assert all(state == "wait" for state, _ in runner.said)


def test_pairing_retries_a_wrong_code_and_saves_the_token(runner, monkeypatch):
    saved = []
    monkeypatch.setattr(worker_main, "load_config", lambda: {**PAIRED, "token": None})
    monkeypatch.setattr(worker_main, "save_config", saved.append)

    def pair(self, code, name):
        if code != "GOOD":
            raise ApiError("Wrong or expired code")
        return "new-token"
    monkeypatch.setattr(Api, "pair", pair)
    runner.answers += ["BAD", " GOOD "]
    assert runner.pair() and saved[0]["token"] == "new-token"


def test_cancelled_pairing_ends_with_a_clear_message(runner, monkeypatch):
    monkeypatch.setattr(worker_main, "load_config", lambda: {**PAIRED, "token": None})
    runner.answers += [None]
    assert not runner.pair() and runner.said[-1][0] == "error"


@pytest.mark.parametrize("status, logins", [({"needs_login": True}, 1), ({"message": "internet is off"}, 0)])
def test_google_opens_only_when_a_sign_in_would_help(runner, monkeypatch, status, logins):
    calls = []
    monkeypatch.setattr(worker_main, "load_config", lambda: PAIRED)
    monkeypatch.setattr(drive, "status", lambda: status)
    monkeypatch.setattr(drive, "login", lambda timeout: calls.append(timeout))
    runner.connect_drive()
    assert len(calls) == logins and runner.drive_ok


def test_expired_drive_token_asks_for_a_sign_in(tmp_path):
    assert drive.status(tmp_path / "missing.json")["needs_login"]


def test_worker_state_restart_and_removed_laptop(runner, monkeypatch):
    left = fake_worker(
        monkeypatch,
        f"print('x {worker_main.READY_LINE}'); print('x {worker_main.JOB_LINE}: a'); raise SystemExit(3)",
        f"print('x {worker_main.READY_LINE}'); raise SystemExit(2)")
    monkeypatch.setattr(runner, "pair", lambda again: False)
    runner.keep_worker_running()
    assert [state for state, _ in runner.said] == ["ready", "busy", "ready"]
    assert not left and not runner.busy


def test_stop_ends_the_worker(runner, monkeypatch):
    fake_worker(monkeypatch, f"import time; print('{worker_main.JOB_LINE}'); time.sleep(60)")
    thread = threading.Thread(target=runner.keep_worker_running)
    thread.start()
    deadline = time.time() + 10
    while not runner.busy and time.time() < deadline:
        time.sleep(0.05)
    assert runner.busy
    runner.stop()
    thread.join(10)
    assert not thread.is_alive()


def test_worker_leaves_when_the_app_is_gone():
    code = ("import time\nfrom clipper.worker import main as m\n"
            "import threading; threading.Thread(target=m.stop_with_app, daemon=True).start()\ntime.sleep(60)")
    worker = subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE)
    worker.stdin.close()
    assert worker.wait(20) == 0


def test_app_worker_never_asks_questions(monkeypatch):
    monkeypatch.setattr(worker_main, "load_config", lambda: {**PAIRED, "token": None})
    monkeypatch.setattr("builtins.input", lambda *a: pytest.fail("no terminal to answer in"))
    assert worker_main.run_worker(app=True) == worker_main.NOT_PAIRED_CODE
