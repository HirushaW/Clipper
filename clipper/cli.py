"""Command line:  python -m clipper <link-or-file> [options]"""
from __future__ import annotations

import argparse
import sys

from .config import ASPECTS, CAPTION_POSITIONS, CROP_MODES, LLM_PROVIDERS, Settings, parse_webcam, parse_weights
from .utils import setup_logging

NOTICE = ("Only clip videos you own or have the creator's permission to clip. "
          "Downloading from YouTube without permission is against YouTube's Terms of Service.")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="clipper",
        description="Turn a long video or stream into short clips, for free. " + NOTICE,
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("source", help="YouTube/Twitch link or a local video file")
    g = p.add_argument_group("what to make")
    g.add_argument("-n", "--clips", type=int, default=5, help="number of clips")
    g.add_argument("--min-len", type=float, default=20, help="minimum clip length (seconds)")
    g.add_argument("--max-len", type=float, default=60, help="maximum clip length (seconds)")
    g.add_argument("--aspect", choices=list(ASPECTS), default="9:16", help="output aspect ratio")
    g.add_argument("--crop", choices=CROP_MODES, default="center",
                   help="how to fit the video: centre crop, follow a face, or fit over a blurred background")
    g = p.add_argument_group("captions")
    g.add_argument("--no-captions", dest="captions", action="store_false", help="turn burned-in captions off")
    g.add_argument("--caption-pos", choices=CAPTION_POSITIONS, default="lower")
    g.add_argument("--caption-size", type=float, default=1.0, help="caption size multiplier")
    g.add_argument("--caption-color", default="white", help="name (white, yellow...) or #RRGGBB")
    g.add_argument("--highlight-color", default="yellow", help="colour of the word being spoken")
    g.add_argument("--words-per-caption", type=int, default=3)
    g = p.add_argument_group("webcam layout (9:16 and 1:1 only)")
    g.add_argument("--webcam", default=None,
                   help="webcam region in the source as x,y,w,h: fractions (0.75,0,0.25,0.25) or pixels")
    g.add_argument("--webcam-height", type=float, default=0.35, help="share of output height for the webcam")
    g = p.add_argument_group("music")
    g.add_argument("--music", default=None, help="path to a royalty-free mp3/wav to mix under the clip")
    g.add_argument("--music-volume", type=float, default=0.12)
    g = p.add_argument_group("analysis")
    g.add_argument("--whisper-model", default="small",
                   help="tiny, base, small, medium, large-v3, turbo (bigger = better but slower)")
    g.add_argument("--language", default=None, help="speech language code, e.g. en, si, ta (default: auto)")
    g.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda"])
    g.add_argument("--chat-delay", type=float, default=8.0, help="seconds chat lags behind the moment")
    g.add_argument("--weights", default=None, help="signal weights, e.g. chat=0.4,heatmap=0.3,audio=0.2,text=0.1")
    g.add_argument("--llm", choices=LLM_PROVIDERS, default="none",
                   help="optional free LLM to re-rank and title clips (needs GROQ_API_KEY / GEMINI_API_KEY / Ollama)")
    g.add_argument("--llm-model", default=None, help="exact model ID from the provider")
    g = p.add_argument_group("download")
    g.add_argument("--max-height", type=int, default=1080, help="max video height to download")
    g.add_argument("--cookies-from-browser", default=None, help="e.g. chrome, firefox, edge (for your own private videos)")
    g.add_argument("--cookies", dest="cookies_file", default=None, help="cookies.txt file")
    p.add_argument("-o", "--out", dest="out_dir", default="output", help="output folder")
    p.add_argument("--analyze-only", action="store_true", help="only list the best moments, don't render")
    p.add_argument("-v", "--verbose", action="store_true")
    return p


def settings_from_args(a: argparse.Namespace) -> Settings:
    return Settings(
        clips=a.clips, min_len=a.min_len, max_len=a.max_len, aspect=a.aspect, crop=a.crop,
        captions=a.captions, caption_pos=a.caption_pos, caption_size=a.caption_size,
        caption_color=a.caption_color, highlight_color=a.highlight_color, words_per_caption=a.words_per_caption,
        webcam=parse_webcam(a.webcam), webcam_height=a.webcam_height, music=a.music,
        music_volume=a.music_volume, whisper_model=a.whisper_model, language=a.language, device=a.device,
        chat_delay=a.chat_delay, weights=parse_weights(a.weights), llm=a.llm, llm_model=a.llm_model,
        max_height=a.max_height, cookies_from_browser=a.cookies_from_browser, cookies_file=a.cookies_file,
        out_dir=a.out_dir,
    ).validate()


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    setup_logging(a.verbose)
    print("NOTE: " + NOTICE, file=sys.stderr)
    try:
        s = settings_from_args(a)
        if a.analyze_only:
            from .pipeline import find_moments
            from .utils import hhmmss
            _, moments = find_moments(a.source, s)
            for i, c in enumerate(moments, 1):
                print(f"{i:2d}. {hhmmss(c.start)}-{hhmmss(c.end)}  score={c.score:.3f}  {c.title}")
            return 0
        from .pipeline import run
        result = run(a.source, s)
    except (ValueError, FileNotFoundError, RuntimeError) as e:
        print(f"\nError: {e}", file=sys.stderr)
        return 1
    print(f"\nSaved {len(result['clips'])} clips to: {result['folder']}")
    for c in result["clips"]:
        print(f"  #{c['rank']} {c['start_hms']} ({c['length']}s) {c['title']}")
    return 0
