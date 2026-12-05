"""Launch the Clipper web UI:  python app.py   (add --share for a public link, e.g. on Colab)."""

import argparse
import os
import sys


def on_colab() -> bool:
    return "google.colab" in sys.modules or bool(os.environ.get("COLAB_RELEASE_TAG"))


def main() -> None:
    parser = argparse.ArgumentParser(description="Clipper web UI")
    parser.add_argument("--share", action="store_true", help="create a public gradio.live link")
    parser.add_argument("--port", type=int, default=7860)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--open", action="store_true", help="open the web page in your browser when ready")
    args = parser.parse_args()

    from clipper.webui import launch

    launch(share=args.share or on_colab(), port=args.port, host=args.host, inbrowser=args.open)


if __name__ == "__main__":
    main()
