"""Shared paths and helpers."""
import hashlib, json, os, re, shutil, signal, subprocess, sys, time
from pathlib import Path

VERSION = "9.1"
HERE = Path(__file__).resolve().parent
WINDOWS = os.name == "nt"
# Kept outside the app folder, so a new version finds the models, downloads and clips again.
DATA = Path(os.getenv("CLIPPER_DATA") or Path(os.getenv("LOCALAPPDATA") or Path.home() / ".local/share") / "MyClipper")
VIDEOS = Path(os.getenv("CLIPPER_VIDEOS") or Path.home() / "Videos" / "My Clipper")
DOWNLOADS, CLIPS = VIDEOS / "Downloads", VIDEOS / "Clips"
PROJECTS, WHISPER = DATA / "projects", DATA / "whisper"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PYTHON = sys.executable.replace("pythonw.exe", "python.exe")

DEFAULTS = {
    "look_for": "Everything", "custom": "", "length": "30-60", "count": 0,
    "whisper": "large-v3-turbo", "model": "qwen3:14b",
    "shape": "9:16", "layout": "follow", "captions": "highlight", "color": "yellow",
    "position": "low", "hook": True, "track": True, "voices": True, "music": "fit", "music_volume": 50, "motion": True, "writer": "local", "covers": True, "channel": "", "yt_name": "", "tt_name": "", "fixes": "Chad = chat, Jinxy = Jynxzi, Jinx-y = Jynxzi",
    "quality": "1080", "connections": 16, "after": "nothing", "browser": "none",
}


def about():
    """Name, credit and the optional donation page, read from about.json so the owner can edit it without touching code."""
    info = {"name": "Clipwich", "by": "", "license": "", "donate": "", **(read_json(HERE / "about.json", {}) or {})}
    info["donate"] = info["donate"] if isinstance(info["donate"], str) and info["donate"].startswith("https://") else ""
    return {k: (v if isinstance(v, str) else "") for k, v in info.items()}


def prepare():
    for folder in (DOWNLOADS, CLIPS, PROJECTS, WHISPER):
        folder.mkdir(parents=True, exist_ok=True)
    if WINDOWS:  # tools that setup just installed may not be on PATH yet
        winget = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet"
        extra = [winget / "Links", *winget.glob("Packages/Gyan.FFmpeg*/*/bin"), *winget.glob("Packages/DenoLand.Deno*")]
        os.environ["PATH"] += os.pathsep + os.pathsep.join(str(p) for p in extra if p.exists())


# Harmless warnings that video decoders print when they start in the middle of a stream.
NOISE = re.compile(r"co.located POCs|concealing \d+|error while decoding MB|Invalid NAL|non.existing PPS|"
                   r"mmco: unref short failure|reference picture missing|number of reference frames|"
                   r"corrupt decoded frame|Last message repeated|decode_slice_header|\[(h264|hevc|aac|mp3float|swscaler)\s*@", re.I)


def clean_lines(text):
    return [l for l in str(text).splitlines() if l.strip() and not NOISE.search(l)]


def run(cmd, **kw):
    return subprocess.run([str(c) for c in cmd], text=True, encoding="utf-8", errors="replace",
                          capture_output=True, creationflags=NOWIN, **kw)


def start(cmd, **kw):
    """Start a program whose output is read line by line, and which kill() can stop."""
    return subprocess.Popen([str(c) for c in cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            stdin=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace",
                            env={**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1", "OPENCV_LOG_LEVEL": "SILENT", "OPENCV_FFMPEG_LOGLEVEL": "-8"},
                            creationflags=NOWIN, start_new_session=not WINDOWS, **kw)


def kill(proc):
    """Stop a program and everything it started (ffmpeg, whisper...)."""
    if not proc or proc.poll() is not None:
        return
    if WINDOWS:
        run(["taskkill", "/F", "/T", "/PID", proc.pid])
    else:
        os.killpg(proc.pid, signal.SIGKILL)


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path, value):
    tmp = Path(str(path) + ".tmp")
    tmp.write_text(json.dumps(value), encoding="utf-8")
    tmp.replace(path)


def swap(new, target):
    """Put a finished file in the place of an old one. Windows refuses while a player still has the old one open, so try for a moment."""
    near = Path(str(target) + ".new")
    shutil.copyfile(new, near)
    for left in range(20, -1, -1):
        try:
            near.replace(target)
            return
        except PermissionError:
            if not left:
                near.unlink(missing_ok=True)
                raise ValueError("This clip is open in another program. Close it and try again.") from None
            time.sleep(0.2)


def key_of(video):
    video = Path(video).resolve()
    st = video.stat()
    return hashlib.md5(f"{video}{st.st_size}{int(st.st_mtime)}".encode()).hexdigest()[:14]


def project_file(video):
    return PROJECTS / f"{key_of(video)}.json"
