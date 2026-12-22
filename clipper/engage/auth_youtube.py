"""One-time helper: python -m clipper.engage.auth_youtube  -> prints a YT_REFRESH_TOKEN.

Run it on the laptop, signed in to the ClutchClipz Google account (never the AI-shorts one).
Needs YT_CLIENT_ID and YT_CLIENT_SECRET (an OAuth "Desktop app" client from Google Cloud).
"""

import http.server
import json
import os
import secrets
import urllib.parse
import urllib.request
import webbrowser

# One token for everything the cloud autopilot needs: upload, comment replies, stats and reading the Drive clips.
SCOPE = " ".join([
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/drive.readonly",
])


def main() -> None:
    cid, secret = os.environ["YT_CLIENT_ID"], os.environ["YT_CLIENT_SECRET"]
    state, box = secrets.token_urlsafe(16), {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if q.get("state") == [state] and "code" in q:
                box["code"] = q["code"][0]
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Done. You can close this tab.")

        def log_message(self, *a):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    redirect = f"http://127.0.0.1:{server.server_port}"
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": cid, "redirect_uri": redirect, "response_type": "code", "scope": SCOPE,
        "access_type": "offline", "prompt": "consent", "state": state})
    print("Opening your browser. Sign in as the ClutchClipz account and pick the ClutchClipz channel.")
    webbrowser.open(url)
    server.handle_request()
    data = urllib.parse.urlencode({"code": box["code"], "client_id": cid, "client_secret": secret,
                                   "redirect_uri": redirect, "grant_type": "authorization_code"}).encode()
    with urllib.request.urlopen("https://oauth2.googleapis.com/token", data=data, timeout=30) as r:
        print("YT_REFRESH_TOKEN=" + json.loads(r.read())["refresh_token"])


if __name__ == "__main__":
    main()
