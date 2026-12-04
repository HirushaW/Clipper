"""Simple local web UI (Gradio). Run:  python app.py   then open http://127.0.0.1:7860"""
from __future__ import annotations

import argparse
import os
from pathlib import Path

from .config import ASPECTS, CROP_MODES, DEFAULT_WEIGHTS, LLM_PROVIDERS, Settings, parse_webcam
from .utils import log, setup_logging

PERMISSION_TEXT = ("I own this video/stream, or the creator has given me permission to clip it. "
                   "(Downloading other people's videos without permission is against YouTube's Terms of Service.)")


def _make(source_text, upload, permission, clips, min_len, max_len, aspect, crop, captions, caption_pos,
          caption_size, highlight, webcam, webcam_height, music, music_volume, whisper_model, language,
          llm, llm_model, llm_key, w_chat, w_heat, w_audio, w_text, out_dir, progress=None):
    import gradio as gr

    if not permission:
        raise gr.Error("Please confirm you own this content or have the creator's permission.")
    source = upload if upload else (source_text or "").strip()
    if not source:
        raise gr.Error("Paste a link or upload a video file.")
    if llm == "groq" and llm_key:
        os.environ["GROQ_API_KEY"] = llm_key.strip()
    if llm == "gemini" and llm_key:
        os.environ["GEMINI_API_KEY"] = llm_key.strip()
    try:
        settings = Settings(
            clips=int(clips), min_len=float(min_len), max_len=float(max_len), aspect=aspect, crop=crop,
            captions=bool(captions), caption_pos=caption_pos, caption_size=float(caption_size),
            highlight_color=highlight, webcam=parse_webcam(webcam), webcam_height=float(webcam_height),
            music=music or None, music_volume=float(music_volume), whisper_model=whisper_model,
            language=(language or "").strip() or None, llm=llm, llm_model=(llm_model or "").strip() or None,
            weights={"chat": w_chat, "heatmap": w_heat, "audio": w_audio, "text": w_text},
            out_dir=out_dir or "output",
        ).validate()
    except ValueError as e:
        raise gr.Error(str(e))

    from .pipeline import run

    def cb(frac, msg):
        if progress is not None:
            progress(frac, desc=msg)

    try:
        result = run(source, settings, progress=cb)
    except Exception as e:  # show a friendly message instead of a stack trace
        log.exception("Job failed")
        raise gr.Error(f"Something went wrong: {e}")
    files = [c["file"] for c in result["clips"]]
    table = [[c["rank"], c["start_hms"], c["length"], round(c["score"], 3), c["title"], c["reason"]]
             for c in result["clips"]]
    manifest = str(Path(result["folder"]) / "clips.json")
    first = files[0] if files else None
    msg = f"Done! {len(files)} clips saved in: {result['folder']}"
    for note in result.get("notes", []):
        msg += f"\n\n⚠️ {note}"
    return first, files + [manifest], table, msg


def build_ui():
    import gradio as gr

    with gr.Blocks(title="Clipper - free stream clipper") as demo:
        gr.Markdown("# ✂️ Clipper\nPaste a link (or upload a video), pick your settings, get short clips. "
                    "Free and runs on your own computer or Google Colab.")
        gr.Markdown("**Use it on your own streams, or streams whose creators gave you permission.**")
        with gr.Row():
            with gr.Column(scale=3):
                source = gr.Textbox(label="YouTube / Twitch link", placeholder="https://www.youtube.com/watch?v=...")
                upload = gr.File(label="...or upload a video file", file_types=["video"], type="filepath")
                permission = gr.Checkbox(label=PERMISSION_TEXT, value=False)
                with gr.Row():
                    clips = gr.Slider(1, 30, value=5, step=1, label="Number of clips")
                    min_len = gr.Slider(5, 180, value=20, step=1, label="Min length (s)")
                    max_len = gr.Slider(5, 180, value=60, step=1, label="Max length (s)")
                with gr.Row():
                    aspect = gr.Radio(list(ASPECTS), value="9:16", label="Aspect ratio")
                    crop = gr.Radio(list(CROP_MODES), value="center", label="Framing",
                                    info="center = crop middle, face = follow the face, fit = whole frame on blurred background")
                with gr.Row():
                    captions = gr.Checkbox(value=True, label="Burned-in captions")
                    caption_pos = gr.Radio(["lower", "middle", "upper"], value="lower", label="Caption position")
                    caption_size = gr.Slider(0.5, 2.0, value=1.0, step=0.1, label="Caption size")
                    highlight = gr.Dropdown(["yellow", "green", "cyan", "orange", "pink", "red", "white"],
                                            value="yellow", label="Highlight colour")
                with gr.Accordion("Webcam on top (gaming streams)", open=False):
                    gr.Markdown("Give the webcam box in the original video as **x,y,w,h** fractions of the frame. "
                                "Example: webcam in the top-right quarter = `0.75,0,0.25,0.25`. Leave empty to turn off.")
                    webcam = gr.Textbox(label="Webcam region x,y,w,h", placeholder="0.75,0,0.25,0.25")
                    webcam_height = gr.Slider(0.15, 0.6, value=0.35, step=0.05, label="Webcam share of height")
                with gr.Accordion("Background music", open=False):
                    music = gr.File(label="Royalty-free music (mp3/wav)", file_types=["audio"], type="filepath")
                    music_volume = gr.Slider(0, 0.5, value=0.12, step=0.01, label="Music volume")
                with gr.Accordion("Advanced", open=False):
                    whisper_model = gr.Dropdown(["tiny", "base", "small", "medium", "large-v3", "turbo"],
                                                value="small", label="Whisper model (bigger = better, slower)")
                    language = gr.Textbox(label="Language code (empty = auto)", placeholder="en")
                    llm = gr.Radio(list(LLM_PROVIDERS), value="none", label="Optional free AI ranking",
                                   info="none works fine. ollama = local; groq / gemini = free API key")
                    llm_model = gr.Textbox(label="AI model ID (optional)")
                    llm_key = gr.Textbox(label="API key (groq / gemini only, not saved)", type="password")
                    with gr.Row():
                        w_chat = gr.Slider(0, 1, value=DEFAULT_WEIGHTS["chat"], label="Weight: chat")
                        w_heat = gr.Slider(0, 1, value=DEFAULT_WEIGHTS["heatmap"], label="Weight: most replayed")
                        w_audio = gr.Slider(0, 1, value=DEFAULT_WEIGHTS["audio"], label="Weight: loudness")
                        w_text = gr.Slider(0, 1, value=DEFAULT_WEIGHTS["text"], label="Weight: words")
                    out_dir = gr.Textbox(value="output", label="Output folder")
                go = gr.Button("Make clips", variant="primary")
            with gr.Column(scale=2):
                status = gr.Markdown()
                preview = gr.Video(label="Best clip", height=520)
                files = gr.File(label="All clips + clips.json", file_count="multiple")
                table = gr.Dataframe(headers=["#", "Start", "Length", "Score", "Title", "Why"], wrap=True)

        def make(*args, progress=gr.Progress()):
            return _make(*args, progress=progress)

        go.click(make, inputs=[source, upload, permission, clips, min_len, max_len, aspect, crop, captions,
                               caption_pos, caption_size, highlight, webcam, webcam_height, music, music_volume,
                               whisper_model, language, llm, llm_model, llm_key, w_chat, w_heat, w_audio, w_text,
                               out_dir],
                 outputs=[preview, files, table, status])
    return demo


def main(argv=None):
    p = argparse.ArgumentParser(description="Clipper web UI")
    p.add_argument("--share", action="store_true", help="public gradio.live link (use on Google Colab)")
    p.add_argument("--port", type=int, default=7860)
    p.add_argument("--host", default="127.0.0.1")
    a = p.parse_args(argv)
    setup_logging()
    demo = build_ui()
    demo.queue().launch(server_name=a.host, server_port=a.port, share=a.share,
                        allowed_paths=[str(Path("output").resolve()), str(Path.cwd())])
