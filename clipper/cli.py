"""Command line interface: python -m clipper <link or file> [options]."""

from __future__ import annotations

import argparse
import sys

from . import __version__
from .config import (ASPECTS, CAPTION_POSITIONS, COLORS, CROPS, LLM_PROVIDERS, WHISPER_MODELS,
                     Settings)
from .utils import log, setup_logging


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="clipper",
        description="Turn a long video or stream into short captioned clips. "
                    "Clip only your own content or content you have permission for.",
    )
    parser.add_argument("source", help="video link (anything yt-dlp supports) or a local video file")
    parser.add_argument("--clips", type=int, default=5, help="number of clips, 1-30 (default 5)")
    parser.add_argument("--min-len", type=float, default=20, help="shortest clip in seconds (default 20)")
    parser.add_argument("--max-len", type=float, default=60, help="longest clip in seconds (default 60)")
    parser.add_argument("--aspect", choices=list(ASPECTS), default="9:16", help="output shape (default 9:16)")
    parser.add_argument("--crop", choices=list(CROPS), default="center",
                        help="center, face (auto-center on a face) or fit (whole frame on blurred background)")
    parser.add_argument("--captions", dest="captions", action="store_true", default=True,
                        help="burn in captions (default)")
    parser.add_argument("--no-captions", dest="captions", action="store_false", help="no captions")
    parser.add_argument("--caption-size", type=int, default=80, help="caption size for a 1920-high video (default 80)")
    parser.add_argument("--caption-color", choices=list(COLORS), default="white", help="caption colour (default white)")
    parser.add_argument("--caption-highlight", choices=list(COLORS), default="yellow",
                        help="colour of the word being spoken (default yellow)")
    parser.add_argument("--caption-pos", choices=list(CAPTION_POSITIONS), default="lower",
                        help="caption position (default lower)")
    parser.add_argument("--webcam", default=None, metavar="x,y,w,h",
                        help="webcam region of the source frame, as fractions 0-1 or pixels; "
                             "the webcam goes on top (9:16 and 1:1 only)")
    parser.add_argument("--webcam-height", type=float, default=0.35,
                        help="share of the output height used by the webcam (default 0.35)")
    parser.add_argument("--music", default=None, metavar="FILE", help="royalty-free music file to add")
    parser.add_argument("--music-volume", type=float, default=0.12, help="music volume 0-1 (default 0.12)")
    parser.add_argument("--whisper-model", choices=list(WHISPER_MODELS), default="small",
                        help="speech-to-text model (default small; use base on slow laptops)")
    parser.add_argument("--language", default=None, help="spoken language, e.g. en, si, ta (default auto)")
    parser.add_argument("--device", choices=["auto", "cpu", "cuda"], default="auto",
                        help="where Whisper runs (default auto; use cpu if you see CUDA errors)")
    parser.add_argument("--llm", choices=list(LLM_PROVIDERS), default="none",
                        help="optional re-ranking and titles (default none). Keys: GROQ_API_KEY / GEMINI_API_KEY")
    parser.add_argument("--llm-model", default=None, help="model ID for the chosen LLM provider")
    parser.add_argument("--weights", default=None, metavar="chat=0.4,heatmap=0.3,audio=0.2,text=0.1",
                        help="signal weights")
    parser.add_argument("--chat-delay", type=float, default=8, help="seconds chat lags the moment (default 8)")
    parser.add_argument("--max-height", type=int, default=1080, help="max download height (default 1080)")
    parser.add_argument("--cookies-from-browser", default=None, metavar="BROWSER",
                        help="use your browser login (chrome, firefox, edge ...) for your own private streams")
    parser.add_argument("--cookies", default=None, metavar="FILE", help="cookies.txt file")
    parser.add_argument("--out", default="output", help="output folder (default output)")
    parser.add_argument("--verbose", action="store_true", help="show ffmpeg commands")
    parser.add_argument("--version", action="version", version=f"clipper {__version__}")
    return parser


def settings_from_args(args: argparse.Namespace) -> Settings:
    return Settings(
        source=args.source, clips=args.clips, min_len=args.min_len, max_len=args.max_len,
        aspect=args.aspect, crop=args.crop, captions=args.captions, caption_size=args.caption_size,
        caption_color=args.caption_color, caption_highlight=args.caption_highlight,
        caption_pos=args.caption_pos, webcam=args.webcam, webcam_height=args.webcam_height,
        music=args.music, music_volume=args.music_volume, whisper_model=args.whisper_model,
        language=args.language, device=args.device, llm=args.llm, llm_model=args.llm_model,
        weights=args.weights, chat_delay=args.chat_delay, max_height=args.max_height,
        cookies_from_browser=args.cookies_from_browser, cookies=args.cookies, out=args.out,
    )


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    setup_logging(args.verbose)
    try:
        settings = settings_from_args(args)
    except ValueError as exc:
        parser.error(str(exc))
    log.info("Reminder: clip only content you own or have the creator's permission to clip.")

    from .pipeline import run_pipeline

    try:
        result = run_pipeline(settings)
    except KeyboardInterrupt:
        log.error("Stopped by the user")
        return 130
    except Exception as exc:
        log.error("Clipper stopped: %s", exc)
        if args.verbose:
            raise
        return 1

    print()
    for clip in result["clips"]:
        print(f"{clip['file']}  {clip['start_text'][:8]} to {clip['end_text'][:8]}  "
              f"score {clip['score']:.2f}  {clip['title']}")
    print(f"\nClips and clips.json are in: {result['workdir']}")
    if settings.captions and result["clips"] and not any(c["captions_burned_in"] for c in result["clips"]):
        print("Note: no captions were added (speech-to-text could not run or found no speech; see the log above).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
