"""Gradio web UI. Start it with: python app.py"""

from __future__ import annotations

import os
from pathlib import Path

from . import PERMISSION_NOTICE, __version__
from .config import (ASPECTS, CAPTION_POSITIONS, COLORS, CROPS, DEFAULT_WEIGHTS, LLM_PROVIDERS,
                     WHISPER_MODELS, Settings)
from .llm import PROVIDERS
from .utils import setup_logging

OUT_DIR = "output"

INTRO = f"""
# Clipper {__version__}
Turn a long video or stream into short captioned clips. Everything runs on this computer for free.

**Clip only your own content, or content whose creator gave you permission.** Music you add must be
royalty-free or licensed by you.
"""


def _run(url, file, permission, clips, min_len, max_len, aspect, crop, captions, caption_size,
         caption_color, caption_highlight, caption_pos, webcam, webcam_height, music, music_volume,
         whisper_model, language, llm_provider, llm_model, llm_key, w_chat, w_heatmap, w_audio,
         w_text, chat_delay, max_height, cookies_browser, progress=None):
    import gradio as gr

    from .pipeline import run_pipeline

    if not permission:
        raise gr.Error("Tick the permission box first.")
    source = file or (url or "").strip()
    if not source:
        raise gr.Error("Paste a link or choose a video file.")
    key_env = PROVIDERS.get(llm_provider, {}).get("key_env")
    if key_env and llm_key:
        os.environ[key_env] = llm_key.strip()
    try:
        settings = Settings(
            source=str(source), clips=clips, min_len=min_len, max_len=max_len, aspect=aspect,
            crop=crop, captions=captions, caption_size=caption_size, caption_color=caption_color,
            caption_highlight=caption_highlight, caption_pos=caption_pos,
            webcam=(webcam or "").strip() or None, webcam_height=webcam_height,
            music=music or None, music_volume=music_volume, whisper_model=whisper_model,
            language=(language or "").strip() or None, llm=llm_provider,
            llm_model=(llm_model or "").strip() or None,
            weights={"chat": w_chat, "heatmap": w_heatmap, "audio": w_audio, "text": w_text},
            chat_delay=chat_delay, max_height=max_height,
            cookies_from_browser=(cookies_browser or "").strip() or None, out=OUT_DIR,
        )
    except ValueError as exc:
        raise gr.Error(str(exc)) from None

    def report(fraction: float, message: str) -> None:
        if progress is not None:
            progress(fraction, desc=message)

    try:
        result = run_pipeline(settings, report)
    except Exception as exc:
        raise gr.Error(f"Clipper stopped: {exc}") from None

    gallery = [(clip["path"], f"{index}. {clip['title']}") for index, clip in enumerate(result["clips"], 1)]
    rows = ["| # | Time | Score | Title | Why |", "|---|---|---|---|---|"]
    for index, clip in enumerate(result["clips"], 1):
        title = clip["title"].replace("|", "/")
        reason = (clip["reason"] or "").replace("|", "/")
        rows.append(f"| {index} | {clip['start_text'][:8]} to {clip['end_text'][:8]} | "
                    f"{clip['score']:.2f} | {title} | {reason} |")
    summary = "\n".join(rows) + f"\n\nSaved in `{result['workdir']}`"
    if settings.captions and result["clips"] and not any(c["captions_burned_in"] for c in result["clips"]):
        summary += ("\n\n**Note:** no captions were added. Speech-to-text could not run or found no speech. "
                    "The first run needs internet to download the Whisper model; see the terminal for details.")
    files = [result["report"]] + [clip["path"] for clip in result["clips"]]
    return gallery, files, summary


def build_ui():
    import gradio as gr

    with gr.Blocks(title="Clipper") as demo:
        gr.Markdown(INTRO)
        with gr.Row():
            with gr.Column(scale=1):
                url = gr.Textbox(label="Video or stream link", placeholder="https://www.youtube.com/watch?v=...")
                file = gr.File(label="Or choose a local video file", file_types=["video"], type="filepath")
                with gr.Row():
                    clips = gr.Slider(1, 30, value=5, step=1, label="Number of clips")
                    aspect = gr.Radio(list(ASPECTS), value="9:16", label="Shape")
                with gr.Row():
                    min_len = gr.Slider(5, 180, value=20, step=1, label="Shortest clip (s)")
                    max_len = gr.Slider(5, 180, value=60, step=1, label="Longest clip (s)")
                crop = gr.Radio(list(CROPS), value="center", label="Crop mode",
                                info="center, face (follow a face) or fit (whole frame on a blurred background)")

                with gr.Accordion("Captions", open=False):
                    captions = gr.Checkbox(value=True, label="Burn in captions")
                    with gr.Row():
                        caption_size = gr.Slider(40, 160, value=80, step=2, label="Size")
                        caption_pos = gr.Radio(list(CAPTION_POSITIONS), value="lower", label="Position")
                    with gr.Row():
                        caption_color = gr.Dropdown(list(COLORS), value="white", label="Colour")
                        caption_highlight = gr.Dropdown(list(COLORS), value="yellow", label="Spoken word colour")
                    with gr.Row():
                        whisper_model = gr.Dropdown(list(WHISPER_MODELS), value="small", label="Whisper model",
                                                    info="base is faster on slow laptops")
                        language = gr.Dropdown(["auto", "en", "si", "ta", "hi", "es", "fr", "de", "pt", "ja", "ko"],
                                               value="auto", label="Language", allow_custom_value=True)

                with gr.Accordion("Webcam on top (9:16 and 1:1)", open=False):
                    webcam = gr.Textbox(label="Webcam region x,y,w,h",
                                        placeholder="e.g. 0.72,0.05,0.25,0.30 (fractions) or 1380,40,480,270 (pixels)")
                    webcam_height = gr.Slider(0.15, 0.7, value=0.35, step=0.01, label="Webcam share of the height")

                with gr.Accordion("Music", open=False):
                    music = gr.File(label="Royalty-free music file", file_types=["audio"], type="filepath")
                    music_volume = gr.Slider(0, 1, value=0.12, step=0.01, label="Music volume")

                with gr.Accordion("Optional LLM (re-rank and titles)", open=False):
                    llm_provider = gr.Radio(list(LLM_PROVIDERS), value="none", label="Provider",
                                            info="Clipper works fully without this")
                    llm_model = gr.Textbox(label="Model ID (empty = default)")
                    llm_key = gr.Textbox(label="API key (Groq or Gemini)", type="password")

                with gr.Accordion("Advanced", open=False):
                    with gr.Row():
                        w_chat = gr.Number(value=DEFAULT_WEIGHTS["chat"], label="Weight: chat", minimum=0)
                        w_heatmap = gr.Number(value=DEFAULT_WEIGHTS["heatmap"], label="Weight: heatmap", minimum=0)
                        w_audio = gr.Number(value=DEFAULT_WEIGHTS["audio"], label="Weight: audio", minimum=0)
                        w_text = gr.Number(value=DEFAULT_WEIGHTS["text"], label="Weight: text", minimum=0)
                    with gr.Row():
                        chat_delay = gr.Slider(0, 30, value=8, step=1, label="Chat delay (s)")
                        max_height = gr.Dropdown([480, 720, 1080, 1440, 2160], value=1080, label="Max download height")
                    cookies_browser = gr.Dropdown(["", "chrome", "firefox", "edge", "brave", "safari"], value="",
                                                  label="Use browser login (your own private streams)")

                permission = gr.Checkbox(value=False, label=PERMISSION_NOTICE)
                run_button = gr.Button("Make clips", variant="primary", interactive=False)

            with gr.Column(scale=1):
                gallery = gr.Gallery(label="Clips", columns=2, height=640, object_fit="contain")
                summary = gr.Markdown()
                files = gr.Files(label="Downloads (clips.json and MP4 files)")

        permission.change(lambda ticked: gr.update(interactive=bool(ticked)), permission, run_button)
        run_button.click(
            lambda *args, progress=gr.Progress(): _run(*args, progress=progress),
            inputs=[url, file, permission, clips, min_len, max_len, aspect, crop, captions,
                    caption_size, caption_color, caption_highlight, caption_pos, webcam,
                    webcam_height, music, music_volume, whisper_model, language, llm_provider,
                    llm_model, llm_key, w_chat, w_heatmap, w_audio, w_text, chat_delay, max_height,
                    cookies_browser],
            outputs=[gallery, files, summary],
            api_name="make_clips",
        )
    return demo


def launch(share: bool = False, port: int = 7860, host: str = "127.0.0.1", inbrowser: bool = False) -> None:
    setup_logging()
    Path(OUT_DIR).mkdir(exist_ok=True)
    demo = build_ui()
    demo.queue(default_concurrency_limit=1)
    demo.launch(share=share, server_port=port, server_name=host, inbrowser=inbrowser,
                allowed_paths=[str(Path(OUT_DIR).resolve())])
