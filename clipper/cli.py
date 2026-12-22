"""Command line interface: python -m clipper <link or file> [options]."""

from __future__ import annotations

import argparse
import os
import sys

from . import __version__
from .config import (ASPECTS, CAPTION_POSITIONS, COLORS, CROPS, LLM_PROVIDERS, WHISPER_MODELS,
                     Settings)
from .utils import add_tool_folders_to_path, log, setup_logging


COMMANDS = ("make", "drive-login", "drive-status", "worker", "doctor", "app", "shortcut")


def add_clip_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("source", help="YouTube link or a video file on this computer")
    parser.add_argument("--clips", type=int, default=8, help="number of clips, 1-100 (default 8)")
    parser.add_argument("--min-gap", type=float, default=120, help="seconds between two clips' peaks (default 120)")
    parser.add_argument("--no-audio", dest="use_audio", action="store_false", default=True,
                        help="don't download the sound to measure loudness")
    parser.add_argument("--min-len", type=float, default=20, help="shortest clip in seconds (default 20)")
    parser.add_argument("--max-len", type=float, default=60, help="longest clip in seconds (default 60)")
    parser.add_argument("--aspect", choices=list(ASPECTS), default="9:16", help="output shape (default 9:16)")
    parser.add_argument("--crop", choices=list(CROPS), default="frame",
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
    parser.add_argument("--whisper-model", choices=list(WHISPER_MODELS), default="base",
                        help="speech-to-text model, only used when a video has no captions (default base)")
    parser.add_argument("--language", default=None, help="spoken language, e.g. en, si, ta (default auto)")
    parser.add_argument("--device", choices=["auto", "cpu", "cuda"], default="auto",
                        help="where Whisper runs (default auto; use cpu if you see CUDA errors)")
    parser.add_argument("--llm", choices=list(LLM_PROVIDERS), default="none",
                        help="optional AI titles (default none). Key from --llm-key or GROQ_API_KEY / GEMINI_API_KEY")
    parser.add_argument("--llm-key", default=None, help="API key for the AI titles")
    parser.add_argument("--llm-model", default=None, help="model ID for the chosen LLM provider")
    parser.add_argument("--weights", default=None, metavar="chat=0.35,heatmap=0.25,audio=0.2",
                        help="signal weights")
    parser.add_argument("--chat-delay", type=float, default=8, help="seconds chat lags the moment (default 8)")
    parser.add_argument("--max-height", type=int, default=1080, help="max download height (default 1080)")
    parser.add_argument("--cookies-from-browser", default=None, metavar="BROWSER",
                        help="use your browser login (chrome, firefox, edge ...) for your own private streams")
    parser.add_argument("--cookies", default=None, metavar="FILE", help="cookies.txt file")
    parser.add_argument("--out", default="output", help="work folder (default output)")
    parser.add_argument("--drive", action="store_true", help="upload the clips to Google Drive (run drive-login once)")
    parser.add_argument("--folder", default=None, metavar="PATH",
                        help="copy the clips into PATH/Clipper/... (e.g. your Google Drive for desktop folder)")
    parser.add_argument("--verbose", action="store_true", help="show more detail")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="clipper",
        description="Turn a long video or stream into short captioned clips. "
                    "Clip only content you own or have permission to clip.",
    )
    parser.add_argument("--version", action="version", version=f"clipper {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)
    add_clip_options(sub.add_parser("make", help="make clips from a link or file"))
    sub.add_parser("drive-login", help="connect Google Drive (opens your browser)")
    sub.add_parser("drive-status", help="check the Google Drive connection")
    worker = sub.add_parser("worker", help="run the laptop worker for the Clipper website")
    worker.add_argument("--pair", default=None, metavar="CODE", help="pairing code shown on the website")
    worker.add_argument("--once", action="store_true", help="do at most one job, then stop")
    worker.add_argument("--app", action="store_true", help=argparse.SUPPRESS)
    worker.add_argument("--verbose", action="store_true")
    sub.add_parser("app", help="open the Clipper app: website, updates, Drive sign-in and worker in one")
    shortcut = sub.add_parser("shortcut", help="put a Clipper icon on the Desktop (Windows)")
    shortcut.add_argument("folders", nargs="*", help="other folders to put it in (default: the Desktop)")
    sub.add_parser("doctor", help="check that ffmpeg, Deno and yt-dlp are ready")
    return parser


def settings_from_args(args: argparse.Namespace) -> Settings:
    return Settings(
        source=args.source, clips=args.clips, min_len=args.min_len, max_len=args.max_len,
        aspect=args.aspect, crop=args.crop, captions=args.captions, caption_size=args.caption_size,
        caption_color=args.caption_color, caption_highlight=args.caption_highlight,
        caption_pos=args.caption_pos, webcam=args.webcam, webcam_height=args.webcam_height,
        music=args.music, music_volume=args.music_volume, whisper_model=args.whisper_model,
        language=args.language, device=args.device, llm=args.llm, llm_model=args.llm_model,
        llm_key=args.llm_key or os.environ.get(f"{args.llm.upper()}_API_KEY"), use_audio=args.use_audio,
        min_gap=args.min_gap,
        weights=args.weights, chat_delay=args.chat_delay, max_height=args.max_height,
        cookies_from_browser=args.cookies_from_browser, cookies=args.cookies, out=args.out,
    )


def doctor() -> int:
    import shutil
    import subprocess

    ok = True
    for tool in ("ffmpeg", "ffprobe", "deno"):
        path = shutil.which(tool)
        if not path:
            ok = False
            print(f"MISSING  {tool}")
            continue
        try:
            first = subprocess.run([path, "-version" if tool != "deno" else "--version"],
                                   capture_output=True, text=True, timeout=30).stdout.splitlines()[0]
        except Exception as exc:
            first = f"(could not run: {exc})"
        print(f"ok       {tool}: {first}")
    try:
        import yt_dlp
        print(f"ok       yt-dlp {yt_dlp.version.__version__}")
    except ImportError:
        ok = False
        print("MISSING  yt-dlp (pip install -U \"yt-dlp[default]\")")
    import importlib.util
    if importlib.util.find_spec("faster_whisper"):
        print("ok       faster-whisper")
    else:
        print("optional faster-whisper not installed: captions will come from YouTube's captions only")
    from . import drive
    print(f"drive    {drive.status()['message']}")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] not in COMMANDS and not argv[0].startswith("-"):
        argv = ["make"] + argv  # "clipper <link>" still works
    parser = build_parser()
    args = parser.parse_args(argv)
    setup_logging(getattr(args, "verbose", False))
    add_tool_folders_to_path()

    if args.command == "doctor":
        return doctor()
    if args.command in ("drive-login", "drive-status"):
        from . import drive
        try:
            result = drive.login() if args.command == "drive-login" else drive.status()
        except drive.DriveAuthError as exc:
            print(exc)
            return 1
        print(f"Google Drive: {result['message']}")
        return 0 if result["connected"] else 1
    if args.command == "worker":
        from .worker.main import run_worker
        return run_worker(pair_code=args.pair, once=args.once, app=args.app)
    if args.command == "app":
        from .app import main as run_app
        return run_app()
    if args.command == "shortcut":
        from .app import create_shortcut
        try:
            print("Clipper icon: " + ", ".join(create_shortcut(args.folders)))
        except (RuntimeError, OSError) as exc:
            print(exc)
            return 1
        return 0

    try:
        settings = settings_from_args(args)
    except ValueError as exc:
        parser.error(str(exc))
    log.info("Reminder: clip only content you own or have the creator's permission to clip.")

    from .pipeline import make_clips

    saver_factory = None
    if args.drive or args.folder:
        from . import drive
        saver_factory = (lambda title: drive.DriveSaver(title)) if args.drive else \
            (lambda title: drive.FolderSaver(title, args.folder))

    holder = {}

    def saver(clip):
        if saver_factory is None:
            return None
        if "saver" not in holder:
            holder["saver"] = saver_factory(clip.get("video_title") or "Clipper")
        return holder["saver"](clip)

    try:
        report = make_clips(settings, saver=saver if saver_factory else None,
                            progress=lambda f, m: None)
        if "saver" in holder:
            holder["saver"].save_report(report)
    except KeyboardInterrupt:
        log.error("Stopped by the user")
        return 130
    except Exception as exc:
        log.error("Clipper stopped: %s", exc)
        if getattr(args, "verbose", False):
            raise
        return 1

    print()
    for clip in report["clips"]:
        where = clip.get("drive_link") or clip.get("saved_path") or clip["path"]
        print(f"{clip['file']}  {clip['start']:.0f}s to {clip['end']:.0f}s  score {clip['score']:.2f}  "
              f"{clip['title']}  ->  {where}")
    for note in report["notes"]:
        print(f"Note: {note}")
    print(f"\nWork folder: {report['workdir']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
