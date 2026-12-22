"""The one-click Clipper app: python -m clipper app   (the Clipper icon on the Desktop does this).

One small window instead of a terminal. It opens the website in Chrome, updates Clipper, renews the
Google Drive sign-in when it has expired, and keeps the laptop worker running out of sight. Closing
the window stops Clipper. Everything the terminal used to show goes to ~/.clipper/clipper.log.

`Runner` does the work and never touches the window, so it can be tested without a screen.
"""

from __future__ import annotations

import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

from .utils import add_tool_folders_to_path

ROOT = Path(__file__).resolve().parent.parent
HOME = Path.home() / ".clipper"
LOG_FILE = HOME / "clipper.log"
LOCK_FILE = HOME / "app.lock"
ICON = Path(__file__).with_name("clipper.ico")
SITE = "https://clipper-hirusha-s-projects1.vercel.app"
WINDOWS = sys.platform == "win32"
# The worker gets a console without a window, and FFmpeg and yt-dlp inherit it, so nothing flashes up.
HIDDEN = {"creationflags": subprocess.CREATE_NO_WINDOW} if WINDOWS else {}
LOGIN_TIMEOUT = 300
DRIVE_CHECK_EVERY = 1800
RESTART_WAIT = 10


# ---------------------------------------------------------------- helpers
def single_instance(path: Path = LOCK_FILE):
    """An open, locked file while this is the only Clipper app; None when another one is running."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(path, "a+")
    try:
        handle.seek(0)
        if WINDOWS:
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return handle


def find_chrome() -> str | None:
    for base in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        path = Path(os.environ.get(base) or "", "Google", "Chrome", "Application", "chrome.exe")
        if os.environ.get(base) and path.is_file():
            return str(path)
    return shutil.which("chrome") or shutil.which("google-chrome")


def prefer_chrome() -> None:
    """Make webbrowser.open (also used by the Google sign-in) open Chrome when it is installed."""
    chrome = find_chrome()
    if chrome:
        webbrowser.register("clipper-chrome", None, webbrowser.BackgroundBrowser(chrome), preferred=True)


def create_shortcut(folders: list[str] | None = None) -> list[str]:
    """Put a Clipper icon in the given folders (default: the Desktop). Windows only."""
    if not WINDOWS:
        raise RuntimeError("The Clipper icon is only for Windows. Run: python -m clipper app")
    script = (
        "$ErrorActionPreference = 'Stop'; $shell = New-Object -ComObject WScript.Shell; "
        "$folders = if ($env:CLIPPER_TO) { $env:CLIPPER_TO -split '\\|' } "
        "else { [Environment]::GetFolderPath('Desktop') }; "
        "foreach ($folder in $folders) { $link = $shell.CreateShortcut((Join-Path $folder 'Clipper.lnk')); "
        "$link.TargetPath = $env:CLIPPER_EXE; $link.Arguments = '-m clipper app'; "
        "$link.WorkingDirectory = $env:CLIPPER_ROOT; $link.IconLocation = $env:CLIPPER_ICON; "
        "$link.Description = 'Start Clipper'; $link.Save(); $link.FullName }"
    )
    env = {**os.environ, "CLIPPER_EXE": str(Path(sys.executable).with_name("pythonw.exe")),
           "CLIPPER_ROOT": str(ROOT), "CLIPPER_ICON": str(ICON), "CLIPPER_TO": "|".join(folders or [])}
    done = subprocess.run(["powershell", "-NoProfile", "-Command", script], env=env, capture_output=True,
                          text=True, timeout=60, **HIDDEN)
    if done.returncode:
        raise RuntimeError(f"Couldn't create the Clipper icon: {done.stderr.strip()[:300]}")
    return done.stdout.split("\n")[:-1]


# ---------------------------------------------------------------- the work
class Runner:
    """Update, sign in, then keep the worker alive. Reports through `say(state, text)`.

    States: "wait" (starting), "ready", "busy" (making clips), "drive" (needs the Google sign-in)
    and "error". `ask(question)` returns what the person typed, or None if they cancelled.
    """

    def __init__(self, say, ask, log_file: Path = LOG_FILE):
        self.say = say
        self.ask = ask
        self.stopping = threading.Event()
        self.reconnect = threading.Event()
        self.busy = False
        self.drive_ok = True
        self.worker: subprocess.Popen | None = None
        self._guard = threading.Lock()
        log_file.parent.mkdir(parents=True, exist_ok=True)
        fresh = log_file.is_file() and log_file.stat().st_size > 2_000_000
        self.log = open(log_file, "w" if fresh else "a", encoding="utf-8", errors="replace", buffering=1)

    def write(self, text: str) -> None:
        self.log.write(f"[app {time.strftime('%Y-%m-%d %H:%M:%S')}] {text}\n")

    def run(self) -> None:
        try:
            add_tool_folders_to_path()
            self.update()
            if not shutil.which("ffmpeg"):
                self.say("error", 'FFmpeg is missing. Double-click "Start Clipper.bat" once to install it.')
                return
            if self.pair():
                self.connect_drive()
                threading.Thread(target=self.watch_drive, daemon=True).start()
                self.keep_worker_running()
        except Exception as exc:
            self.write(f"{exc.__class__.__name__}: {exc}")
            self.say("error", f"Clipper couldn't start: {str(exc)[:160]}")

    # ------------------------------------------------------------ steps
    def command(self, *cmd: str, timeout: int = 900) -> bool:
        """Run a command out of sight with its output in the log. False if it failed."""
        self.write("> " + " ".join(cmd))
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
        try:
            return subprocess.run(cmd, cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=self.log,
                                  stderr=subprocess.STDOUT, timeout=timeout, **HIDDEN).returncode == 0
        except (OSError, subprocess.TimeoutExpired) as exc:
            self.write(str(exc))
            return False

    def update(self) -> None:
        """Newest Clipper and yt-dlp. Offline or failed updates never stop Clipper from starting."""
        self.say("wait", "Checking for updates")
        if (ROOT / ".git").exists() and shutil.which("git"):
            self.command("git", "pull", "--ff-only", "--quiet", timeout=60)
        wanted, installed = ROOT / "pyproject.toml", Path(sys.prefix) / "installed-pyproject.toml"
        if wanted.is_file() and (not installed.is_file() or installed.read_bytes() != wanted.read_bytes()):
            self.say("wait", "Installing an update. This can take a few minutes")
            if self.command(sys.executable, "-m", "pip", "install", "-e", ".[laptop]"):
                shutil.copyfile(wanted, installed)
        self.command(sys.executable, "-m", "pip", "install", "-q", "-U", "yt-dlp[default]", timeout=300)

    def pair(self, again: bool = False) -> bool:
        """Connect this laptop to the website, once. False if the person cancelled."""
        from .worker.api import Api, ApiError
        from .worker.main import load_config, save_config

        config = load_config()
        if config.get("token") and not again:
            return True
        webbrowser.open(f"{SITE}/laptop")
        problem = ""
        while not self.stopping.is_set():
            self.say("wait", "Connect this laptop to the website")
            for key, label in (("supabase_url", "Project address"), ("supabase_key", "Public key")):
                if not config[key]:
                    config[key] = (self.ask(f"{label} (copy it from the Laptop page in Chrome)") or "").strip()
            code = self.ask(f"{problem}Pairing code (press Make a pairing code on the Laptop page)")
            if not code or not config["supabase_url"] or not config["supabase_key"]:
                self.say("error", "This laptop isn't connected to the website yet. Open Clipper again to do it.")
                return False
            try:
                config["token"] = Api(config["supabase_url"], config["supabase_key"]).pair(code.strip(),
                                                                                         config["name"])
                save_config(config)
                return True
            except Exception as exc:
                problem = f"That didn't work: {str(exc)[:160]}\n\n"
                if not isinstance(exc, ApiError):       # a mistyped address, not a wrong code
                    config["supabase_url"] = config["supabase_key"] = ""
        return False

    def connect_drive(self) -> None:
        """Open the Google sign-in when it is missing or expired. Clipper still starts without it."""
        from . import drive
        from .worker.main import load_config

        self.drive_ok = True
        if load_config()["save_mode"] != "drive" or not drive.status().get("needs_login"):
            return
        self.say("wait", "Sign in to Google in Chrome, so clips can be saved to your Drive")
        try:
            drive.login(timeout=LOGIN_TIMEOUT)
        except Exception as exc:
            self.write(f"Drive sign-in: {exc.__class__.__name__}: {exc}")
            self.drive_ok = False

    def watch_drive(self) -> None:
        """Google ends the sign-in after 7 days, so look again while Clipper stays open."""
        from . import drive
        from .worker.main import load_config

        while not self.stopping.is_set():
            asked = self.reconnect.wait(DRIVE_CHECK_EVERY)
            if self.stopping.is_set():
                return
            if asked:
                self.connect_drive()
                self.reconnect.clear()
            elif load_config()["save_mode"] == "drive":
                self.drive_ok = not drive.status().get("needs_login")
            self.say_state()

    # ------------------------------------------------------------ worker
    def say_state(self) -> None:
        if self.worker is None:
            return
        if self.busy:
            self.say("busy", "Making clips. Follow it in Chrome")
        elif not self.drive_ok:
            self.say("drive", "Google Drive isn't connected, so clips can't be saved yet")
        else:
            self.say("ready", "Ready. Paste a link on the website")

    def keep_worker_running(self) -> None:
        from .worker.main import JOB_LINE, NOT_PAIRED_CODE, READY_LINE, RESTART_CODE

        while not self.stopping.is_set():
            with self._guard:
                if self.stopping.is_set():
                    return
                # stdin stays open for as long as this app lives; the worker stops when it closes.
                self.worker = subprocess.Popen(
                    [sys.executable.replace("pythonw.exe", "python.exe"), "-u", "-m", "clipper", "worker", "--app"],
                    cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                    encoding="utf-8", errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8"}, **HIDDEN)
            for line in self.worker.stdout:
                self.log.write(line)
                if JOB_LINE in line or READY_LINE in line:
                    self.busy = JOB_LINE in line
                    self.say_state()
            code = self.worker.wait()
            self.busy, self.worker = False, None
            if self.stopping.is_set():
                return
            if code == NOT_PAIRED_CODE:
                if not self.pair(again=True):
                    return
            elif code != RESTART_CODE:
                self.write(f"The worker stopped with code {code}")
                self.say("wait", "Clipper stopped unexpectedly. Starting it again")
                self.stopping.wait(RESTART_WAIT)

    def stop(self) -> None:
        self.stopping.set()
        self.reconnect.set()
        with self._guard:
            worker = self.worker
        if worker is None or worker.poll() is not None:
            return
        if WINDOWS:     # also ends the FFmpeg or yt-dlp it is running
            subprocess.run(["taskkill", "/PID", str(worker.pid), "/T", "/F"], capture_output=True, **HIDDEN)
        else:
            worker.terminate()


# ---------------------------------------------------------------- the window
COLORS = {"wait": "#FFB547", "ready": "#5BD6A2", "busy": "#6EC1FF", "drive": "#FFB547", "error": "#FF5A6E"}
PAGE, INK, MUTED, RAISED = "#1A1F2E", "#F2F4F8", "#A9B1C3", "#2A3146"


class Window:
    def __init__(self):
        import tkinter as tk

        self.events: queue.Queue = queue.Queue()
        self.settled = False
        self.root = root = tk.Tk()
        root.title("Clipper")
        root.configure(bg=PAGE, padx=20, pady=18)
        root.resizable(False, False)
        if WINDOWS:
            root.iconbitmap(default=str(ICON))
        root.protocol("WM_DELETE_WINDOW", self.close)

        line = tk.Frame(root, bg=PAGE)
        line.pack(anchor="w")
        self.dot = tk.Label(line, text="\u25cf", bg=PAGE, fg=COLORS["wait"], font=("Segoe UI", 14))
        self.dot.pack(side="left", anchor="n")
        self.text = tk.Label(line, text="Starting", bg=PAGE, fg=INK, font=("Segoe UI", 11), wraplength=330,
                             width=38, justify="left", anchor="nw")
        self.text.pack(side="left", padx=(8, 0), pady=(4, 0))
        tk.Label(root, text="You can minimise this window. Closing it stops Clipper.", bg=PAGE, fg=MUTED,
                 font=("Segoe UI", 9)).pack(anchor="w", pady=(4, 14))

        row = tk.Frame(root, bg=PAGE)
        row.pack(anchor="w")

        def button(label, action, color=RAISED, ink=INK):
            return tk.Button(row, text=label, command=action, bg=color, fg=ink, activebackground=color,
                             activeforeground=ink, relief="flat", bd=0, padx=14, pady=7, cursor="hand2",
                             font=("Segoe UI", 10))

        button("Open Clipper", lambda: webbrowser.open(SITE), COLORS["error"], PAGE).pack(side="left")
        self.drive_button = button("Connect Google Drive", self.reconnect_drive)
        self.log_button = button("Show details", self.show_log)
        self.log_button.pack(side="left", padx=(8, 0))

        # Windows restores a minimised window with the size it had as an icon: only a title bar. A floor
        # and going back to the natural size whenever the window appears keep the whole of it visible.
        root.update_idletasks()
        root.minsize(root.winfo_reqwidth(), root.winfo_reqheight())
        root.bind("<Map>", lambda event: event.widget is root and root.geometry(""))

        self.runner = Runner(lambda *event: self.events.put(event), self.ask)

    # The runner lives in another thread, and only this thread may touch the window.
    def ask(self, question: str) -> str | None:
        answer: queue.Queue = queue.Queue()
        self.events.put(("ask", question, answer))
        return answer.get()

    def poll(self) -> None:
        while not self.events.empty():
            event = self.events.get()
            if event[0] == "ask":
                from tkinter import simpledialog
                self.front()
                event[2].put(simpledialog.askstring("Clipper", event[1], parent=self.root))
            else:
                self.show(*event)
        self.root.after(200, self.poll)

    def show(self, state: str, text: str) -> None:
        self.dot.configure(fg=COLORS[state])
        self.text.configure(text=text)
        if state == "drive":
            self.drive_button.pack(side="left", padx=(8, 0), before=self.log_button)
        else:
            self.drive_button.pack_forget()
        if state in ("drive", "error"):
            self.front()
        elif state in ("ready", "busy") and not self.settled:   # get out of the way once, when all is well
            self.settled = True
            self.root.after(2500, self.root.iconify)

    def front(self) -> None:
        self.settled = True
        self.root.deiconify()
        self.root.lift()

    def reconnect_drive(self) -> None:
        self.runner.reconnect.set()

    @staticmethod
    def show_log() -> None:
        if WINDOWS:
            os.startfile(LOG_FILE)
        else:
            webbrowser.open(LOG_FILE.as_uri())

    def close(self) -> None:
        if self.runner.busy:
            from tkinter import messagebox
            if not messagebox.askyesno("Clipper", "Clipper is making clips. Stop it anyway?", parent=self.root):
                return
        self.root.withdraw()
        self.runner.stop()
        self.root.destroy()

    def run(self) -> None:
        threading.Thread(target=self.runner.run, daemon=True).start()
        self.poll()
        self.root.mainloop()


def main() -> int:
    HOME.mkdir(parents=True, exist_ok=True)
    if sys.stdout is None:      # started by pythonw: there is no terminal to print to
        sys.stdout = sys.stderr = open(LOG_FILE, "a", encoding="utf-8", errors="replace", buffering=1)
    prefer_chrome()
    webbrowser.open(SITE)
    lock = single_instance()
    if lock is None:            # already running: the second click only opens the website
        return 0
    if WINDOWS:                 # its own taskbar button and icon instead of Python's
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Clipper.App")
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    Window().run()
    lock.close()
    return 0
