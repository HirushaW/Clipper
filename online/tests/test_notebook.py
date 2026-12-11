"""Run the notebook's own code cells with Colab and Google stubbed out (no network)."""

import ast
import builtins
import json
import sys
import types
from pathlib import Path

import nbformat
import pytest

from clipper_online import youtube_api
from fakes import RoutingHttp, services
from test_pipeline import VID, _routes
from test_signin_extras import DESKTOP

NB = Path(__file__).resolve().parent.parent / "notebooks" / "Clipper_Online_Colab.ipynb"


def _cells():
    nb = nbformat.read(NB, as_version=4)
    nbformat.validate(nb)
    return [c.source for c in nb.cells if c.cell_type == "code"]


def _python(source):
    # IPython shell lines ("!pip ...") are not Python; Colab runs them, we skip them
    return "\n".join("pass  # " + l if l.lstrip().startswith("!") else l for l in source.splitlines())


def test_notebook_is_valid_and_has_no_gradio():
    text = NB.read_text(encoding="utf-8")
    assert "gradio" not in text.lower() and "share=True" not in text
    for source in _cells():
        ast.parse(_python(source))
    assert 'git+https://github.com/HirushaW/Clipper@{REF}#subdirectory=online' in _cells()[0]


def test_notebook_runs_end_to_end(tmp_path, monkeypatch):
    # --- fake google.colab
    colab = types.ModuleType("google.colab")
    colab.drive = types.SimpleNamespace(mount=lambda path, force_remount=False: None)
    colab.userdata = types.SimpleNamespace(get=lambda name: json.dumps(DESKTOP) if name == "CLIENT_SECRET_JSON" else None)
    colab.files = types.SimpleNamespace(upload=lambda: {})
    monkeypatch.setitem(sys.modules, "google.colab", colab)
    import google
    monkeypatch.setattr(google, "colab", colab, raising=False)

    drive_dir = tmp_path / "drive"

    class FakeCreds:
        def to_json(self):
            return "{}"

    monkeypatch.setattr(youtube_api, "finish_sign_in", lambda flow, pasted: FakeCreds())
    monkeypatch.setattr(builtins, "input", lambda prompt="": "http://localhost/?code=abc")
    http = RoutingHttp(_routes())
    monkeypatch.setattr(youtube_api, "build_services", lambda creds: services(http))

    cells = _cells()
    ns = {}
    exec(compile(_python(cells[0]), "cell1", "exec"), ns)   # install (pip skipped) + import
    cell2 = cells[1].replace('"/content/drive/MyDrive/ClipperOnline"', repr(str(drive_dir)))
    assert cell2 != cells[1]
    exec(compile(_python(cell2), "cell2", "exec"), ns)   # sign in
    assert (tmp_path / "drive" / "youtube_token.json").exists()
    # a recorded chat from step 3 is picked up automatically in step 4
    chats = tmp_path / "drive" / "chats"
    chats.mkdir(parents=True)
    lines = [{"t": float(t), "text": "hi"} for t in range(0, 3600, 12)]
    lines += [{"t": 1508 + i * 0.2, "text": "LOL W"} for i in range(80)]
    (chats / f"{VID}.jsonl").write_text("\n".join(json.dumps(l) for l in lines))
    step4 = cells[3].replace('STREAM_LINK = ""', f'STREAM_LINK = "https://youtu.be/{VID}"')
    step4 = step4.replace("READ_PUBLIC_CHAT_REPLAY = True", "READ_PUBLIC_CHAT_REPLAY = False")
    step4 = step4.replace('"/content/clipper_online_work"', repr(str(tmp_path / "work")))
    exec(compile(_python(step4), "cell4", "exec"), ns)
    result = ns["result"]
    assert result["clips"] and result["counts"]["chat_messages"] > 300
    assert any(c["start"] <= 1500 <= c["end"] for c in result["clips"][:2])
    assert (tmp_path / "drive" / "results" / f"clips_{VID}.csv").exists()


def test_sign_in_cell_upload_once_retry_and_drive_fallback(tmp_path, monkeypatch, capsys):
    uploads = []

    def upload():
        uploads.append(1)
        return {"client.json": json.dumps(DESKTOP).encode()}

    def no_secret(name):
        raise RuntimeError("SecretNotFoundError")

    calls = {"mount": 0}

    def mount(path, force_remount=False):
        calls["mount"] += 1
        raise ValueError("mount failed")

    colab = types.ModuleType("google.colab")
    colab.drive = types.SimpleNamespace(mount=mount)
    colab.userdata = types.SimpleNamespace(get=no_secret)
    colab.files = types.SimpleNamespace(upload=upload)
    monkeypatch.setitem(sys.modules, "google.colab", colab)
    import google
    monkeypatch.setattr(google, "colab", colab, raising=False)

    answers = iter(["hirusha@gmail.com", "http://localhost/?code=4/0Agood-code-1234567890"])
    monkeypatch.setattr(builtins, "input", lambda prompt="": next(answers))

    class FakeCreds:
        def to_json(self):
            return "{}"

    def finish(flow, pasted):
        youtube_api._extract_code(pasted)  # real validation (rejects the email)
        return FakeCreds()

    monkeypatch.setattr(youtube_api, "finish_sign_in", finish)
    monkeypatch.setattr(youtube_api, "build_services", lambda creds: services(RoutingHttp(_routes())))

    local = tmp_path / "local"
    cell2 = _cells()[1].replace('"/content/ClipperOnline"', repr(str(local)))
    ns = {}
    exec(compile(_python(_cells()[0]), "cell1", "exec"), ns)
    exec(compile(_python(cell2), "cell2", "exec"), ns)
    out = capsys.readouterr().out
    assert calls["mount"] == 2 and "WITHOUT Drive" in out          # tried twice, then carried on
    assert "looks like an email" in out and "Signed in as: Me" in out  # retried after the email
    assert uploads == [1] and (local / "client_secret.json").exists()
    # next session: the saved client file is used, no upload, saved token reused
    (local / "youtube_token.json").unlink()
    answers2 = iter(["http://localhost/?code=4/0Agood-code-1234567890"])
    monkeypatch.setattr(builtins, "input", lambda prompt="": next(answers2))
    exec(compile(_python(cell2), "cell2b", "exec"), ns)
    assert uploads == [1]
