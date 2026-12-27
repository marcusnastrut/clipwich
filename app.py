"""Clipwich. Starts a small private server on this computer and opens the window."""
import json, mimetypes, os, queue, re, secrets, subprocess, sys, tempfile, threading, time, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
import core, cover, groq, music, post, recheck, space, stats, twitch
from downloads import Queue

core.prepare()
TOKEN = secrets.token_urlsafe(24)
SETTINGS_FILE = core.DATA / "settings.json"
settings = {**core.DEFAULTS, **{k: v for k, v in (core.read_json(SETTINGS_FILE, {}) or {}).items() if k in core.DEFAULTS}}
VIDEO_TYPES = (".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".ts")
opened = set()          # files the person opened from elsewhere, which the player may read
last_seen = time.time()


class Clipper:
    """Runs one clipping job at a time; the rest wait."""
    def __init__(self):
        self.jobs, self.proc, self.stopping = queue.Queue(), None, False
        self.state = {"kind": "", "running": False, "pct": 0, "text": "", "error": "", "video": "", "log": []}
        self.current, self.rev = "", 0
        threading.Thread(target=self._loop, daemon=True).start()

    def add(self, task, video="", then=None, **extra):
        self.jobs.put(({"task": task, "video": video, "settings": dict(settings), **extra}, then))

    def busy(self):
        return self.state["running"] or not self.jobs.empty()

    def cancel(self):
        while not self.jobs.empty():
            self.jobs.get_nowait()
        self.stopping = self.state["running"]
        core.kill(self.proc)

    def _loop(self):
        while True:
            job, then = self.jobs.get()
            self.stopping = False
            self.state = {"kind": job["task"], "running": True, "pct": 0, "text": "Starting", "error": "", "video": job["video"], "log": []}
            try:
                self._run(job)
            except Exception as e:
                self.state["error"] = str(e)
            if self.stopping:
                self.state.update(error="", text="Cancelled")
            elif not self.state["error"]:
                self.state.update(pct=100, text="Done")
                if then:
                    then()
            self.rev += 1
            self.state["running"] = False

    def _run(self, job):
        s = self.state
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "job.json"
            core.write_json(file, job)
            self.proc = core.start([core.PYTHON, "-u", core.HERE / "engine.py", file], cwd=core.HERE)
            if self.stopping:
                core.kill(self.proc)
            for line in self.proc.stdout:
                line = line.rstrip()
                if line.startswith("@{"):
                    data = json.loads(line[1:])
                    if "facecam" in data:
                        save_project(job["video"], facecam=data["facecam"])
                    else:
                        s.update(data)
                elif line and not core.NOISE.search(line):
                    s["log"] = (s["log"] + [line])[-200:]
                    with open(core.DATA / "clipper.log", "a", encoding="utf-8") as f:
                        f.write(line + "\n")
            if self.proc.wait():
                lines = [l for l in s["log"] if l.startswith("ERROR")] or [l for l in s["log"] if "error" in l.lower()] \
                    or s["log"] or ["It stopped unexpectedly. Open Settings and press Check everything."]
                s["error"] = lines[-1].replace("ERROR: ", "")


def project(video):
    return {"video": video, "moments": [], "loudness": [], "duration": 0, "facecam": None, "note": "",
            **(core.read_json(core.project_file(video), {}) or {}), "name": Path(video).name}


def save_project(video, **change):
    data = project(video)
    data.pop("name")
    core.write_json(core.project_file(video), {**data, **change})


def open_video(path):
    path = Path(path).resolve()
    if not path.is_file() or path.suffix.lower() not in VIDEO_TYPES:
        raise ValueError("That file isn't a video this app can open.")
    opened.add(path)
    clipper.current = str(path)
    clipper.rev += 1


def after_hot(item):
    """A moment from the Trending tab: make it straight away and put it in the Library."""
    video, info = item["path"], item["hot"]

    def ready():
        folder = core.CLIPS / engine_safe(Path(video).stem)
        post.save_streamer(folder.name, info["streamer"])
        clipper.add("export", video, then=lambda: twitch.remember(info["id"]), clips=project(video)["moments"], facecam=None)
    clipper.add("hot", video, then=ready, moment=info)


def engine_safe(text):
    import engine
    return engine.safe(text)


def after_download(item):
    if item.get("hot"):
        return after_hot(item)
    if settings["after"] == "nothing":
        return
    video = item["path"]

    def found():
        if settings["after"] == "export":
            clips = project(video)["moments"]
            clipper.add("export", video, clips=clips, facecam=project(video)["facecam"])
    if not clipper.current or not project(clipper.current)["moments"]:
        open_video(video)
    clipper.add("find", video, then=found)


clipper = Clipper()
downloads = Queue(settings, after_download)
update = {"running": False, "text": ""}


def update_downloader(force=False):
    """Sites change often, so a fresh yt-dlp is what keeps downloads working. Checked once a day."""
    mark = core.DATA / "updated"
    if update["running"] or (not force and mark.exists() and time.time() - mark.stat().st_mtime < 86400):
        return
    if downloads.busy():
        if force:
            raise ValueError("Wait for the downloads to finish first.")
        return
    update.update(running=True, text="Updating the downloader")
    downloads.ready.clear()

    def work():
        try:
            r = core.run([core.PYTHON, "-m", "pip", "install", "-U", "--disable-pip-version-check", "yt-dlp[default,curl-cffi]"])
            version = core.run([core.PYTHON, "-m", "yt_dlp", "--version"]).stdout.strip()
            if r.returncode == 0:
                mark.touch()
            update["text"] = f"Downloader {version} is up to date" if r.returncode == 0 else "Couldn't update. Check your internet."
        finally:
            update["running"] = False
            downloads.ready.set()
    threading.Thread(target=work, daemon=True).start()


def pick_file():
    code = ("import tkinter as t;from tkinter import filedialog as f;r=t.Tk();r.withdraw();r.attributes('-topmost',1);"
            "print(f.askopenfilename(parent=r,title='Open a video',filetypes=[('Video','*.mp4 *.mov *.mkv *.webm *.avi *.m4v *.ts')]))")
    return core.run([core.PYTHON, "-X", "utf8", "-c", code]).stdout.strip()


def show_in_folder(path):
    path = Path(path)
    if core.WINDOWS:
        subprocess.Popen(f'explorer /select,"{path}"' if path.is_file() else ["explorer", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path if path.is_dir() else path.parent)])


def library():
    files = sorted(core.CLIPS.rglob("*.mp4"), key=lambda p: -p.stat().st_mtime)[:200]
    checked = recheck.results()
    return [{"posted": post.posted(p), "check": checked.get(str(p)), "path": str(p), "name": p.stem, "source": p.parent.name, "size": p.stat().st_size,
             "music": music.name_of(p), "made": p.stat().st_mtime, "cover": cover.image_of(p).stat().st_mtime if cover.image_of(p).exists() else 0,
             "thumb": str(cover.image_of(p)) if cover.image_of(p).exists() else str(p.with_suffix(".jpg")) if p.with_suffix(".jpg").exists() else "",
             "post": p.with_suffix(".txt").read_text(encoding="utf-8") if p.with_suffix(".txt").exists() else p.stem} for p in files]


def allowed(path):
    path = Path(path).resolve()
    return path in opened or any(path.is_relative_to(d.resolve()) for d in (core.DOWNLOADS, core.CLIPS, core.PROJECTS, music.BUILT_IN, music.OWN, music.SOUND, cover.FOLDER))


def frame(video, at):
    out = core.PROJECTS / f"{core.key_of(video)}-frame.jpg"
    out.unlink(missing_ok=True)
    core.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", float(at), "-i", video, "-frames:v", "1", "-vf", "scale=960:-2", out])
    if not out.exists():
        raise ValueError("Couldn't read a picture from the video at this point.")
    return str(out)


def change_settings(new):
    for k, v in new.items():
        if k in core.DEFAULTS and type(v) is type(core.DEFAULTS[k]):
            settings[k] = v
    settings["connections"] = min(max(settings["connections"], 1), 32)
    core.write_json(SETTINGS_FILE, settings)


def need_video():
    if not clipper.current or not Path(clipper.current).exists():
        raise ValueError("Open a video first.")
    return clipper.current


def do_export(b):
    clips = [c for c in b["clips"] if float(c["end"]) > float(c["start"]) >= 0]
    if not clips:
        raise ValueError("Tick at least one moment to export.")
    video = need_video()
    clipper.add("export", video, clips=clips, facecam=project(video)["facecam"])


def own_clip(b):
    path = Path(b["path"]).resolve()
    if not path.is_relative_to(core.CLIPS.resolve()) or not path.is_file():
        raise ValueError("That clip isn't in your library any more.")
    return path


def trending(b):
    who = twitch.streamers(b.get("language", ""), b.get("game", ""), b.get("search", ""))
    return {"streamers": who, "games": twitch.games()}


def who_to_clip(b):
    return {**stats.streamers(b.get("language", ""), b.get("game", "")), "games": twitch.games()}


def read_stats(b):
    names = {"youtube": stats.account(b.get("youtube", "")), "tiktok": stats.account(b.get("tiktok", ""))}
    change_settings({"yt_name": names["youtube"], "tt_name": names["tiktok"]})
    return {**stats.refresh(names), "names": names}


def open_video_page(b):
    if not re.fullmatch(r"https://www\.(youtube\.com/shorts/[\w\-]+|tiktok\.com/@[\w.\-]+/video/\d+)", str(b["url"])):
        raise ValueError("That isn't one of your videos.")
    webbrowser.open(b["url"])


def clip_this(b):
    c = b["clip"]
    if any(i.get("hot", {}).get("id") == c["id"] and i["status"] in ("waiting", "starting", "downloading", "finishing") for i in downloads.items):
        raise ValueError("This clip is already being made.")
    downloads.add_hot(*twitch.order(c))


def post_save(b):
    clip = own_clip(b)
    if isinstance(b.get("channel"), str) and b["channel"].strip()[:60] != settings["channel"]:
        change_settings({"channel": b["channel"].strip()[:60]})
    post.save(clip, b.get("texts"), b.get("streamer"), b.get("posted"))


def post_ideas(b):
    clip = own_clip(b)
    known = post.details(clip, settings)
    clipper.add("post", str(clip), title=known["title"], streamer=known["streamer"])


def post_open(b):
    clip = own_clip(b)
    post.open_page(b["site"])
    show_in_folder(clip)


def not_being_made(clip):
    """A clip that is being made again would be overwritten a moment later."""
    if clipper.busy() and clipper.state["kind"] in ("recheck", "export"):
        raise ValueError("Clips are being made right now. Wait until that's done.")
    return clip


def pages(folder):
    """The window's own files, by name, so nothing else can be asked for."""
    return {f"/{p.name}": p for p in folder.iterdir() if p.suffix in (".css", ".js", ".woff")}


def do_recheck(b):
    paths = b.get("paths") or []
    if any(not Path(p).resolve().is_relative_to(core.CLIPS.resolve()) or not Path(p).is_file() for p in paths):
        raise ValueError("That clip isn't in your library any more.")
    if clipper.state["kind"] == "recheck" and clipper.busy():
        raise ValueError("Clips are already being checked.")
    if not paths and not any(core.CLIPS.rglob("*.mp4")):
        raise ValueError("There are no clips to check yet.")
    clipper.add("recheck", paths=paths, every=bool(b.get("every")))


def delete_stream(b):
    path = Path(b["path"]).resolve()
    if clipper.busy():
        raise ValueError("Clipwich is working. Delete streams when it's done.")
    space.delete_stream(path)
    if clipper.current and Path(clipper.current).resolve() == path:
        clipper.current = ""
        clipper.rev += 1


ACTIONS = {
    "recheck": do_recheck,
    "twitch_key": lambda b: twitch.save_key(str(b.get("id", "")), str(b.get("secret", ""))),
    "twitch_page": lambda b: bool(webbrowser.open(twitch.CONSOLE)),
    "trending": trending,
    "hot_clips": lambda b: twitch.clips(b["who"], b.get("period", "day")),
    "hot_watch": lambda b: bool(webbrowser.open(twitch.clip_page(b["url"]))),
    "clip_this": clip_this,
    "tracks": lambda b: music.catalog(),
    "clip_music": lambda b: music.details(own_clip(b)),
    "clip_music_save": lambda b: music.change(not_being_made(own_clip(b)), b.get("mix")),
    "cover": lambda b: cover.details(own_clip(b)),
    "cover_preview": lambda b: cover.preview(own_clip(b), b.get("choice")),
    "cover_save": lambda b: cover.save(own_clip(b), b.get("choice")),
    "space": lambda b: space.report(),
    "space_clean": lambda b: space.clean(),
    "delete_stream": delete_stream,
    "delete_clip": lambda b: space.delete_clip(not_being_made(own_clip(b))),
    "music_folder": lambda b: music.prepare() or show_in_folder(music.OWN),
    "who_to_clip": who_to_clip,
    "live_viewers": lambda b: twitch.viewers(b["ids"]),
    "my_stats": lambda b: stats.mine(),
    "read_stats": read_stats,
    "open_video_page": open_video_page,
    "post": lambda b: post.details(own_clip(b), settings),
    "post_save": post_save,
    "post_ideas": post_ideas,
    "post_open": post_open,
    "download": lambda b: downloads.add(b["links"], b.get("start", ""), b.get("end", "")),
    "download_cancel": lambda b: downloads.cancel(b["id"]),
    "download_retry": lambda b: downloads.retry(b["id"]),
    "download_remove": lambda b: downloads.remove(b["id"]),
    "pick": lambda b: (lambda p: open_video(p) if p else None)(pick_file()),
    "open": lambda b: open_video(b["path"]),
    "project": lambda b: project(clipper.current) if clipper.current and Path(clipper.current).exists() else None,
    "moments": lambda b: save_project(need_video(), moments=b["moments"]),
    "find": lambda b: clipper.add("find", need_video()),
    "export": do_export,
    "cancel": lambda b: clipper.cancel(),
    "frame": lambda b: frame(need_video(), b["at"]),
    "facecam": lambda b: save_project(need_video(), facecam=b["box"]),
    "facecam_auto": lambda b: clipper.add("facecam", need_video()),
    "settings": lambda b: change_settings(b),
    "groq_key": lambda b: groq.save_key(str(b.get("key", ""))),
    "groq_page": lambda b: bool(webbrowser.open(groq.KEYS_PAGE)),
    "library": lambda b: library(),
    "show": lambda b: show_in_folder(b["path"]) if allowed(b["path"]) else None,
    "folder": lambda b: show_in_folder({"clips": core.CLIPS, "downloads": core.DOWNLOADS}[b["which"]]),
    "update": lambda b: update_downloader(True),
    "check": lambda b: clipper.add("check"),
    "donate": lambda b: webbrowser.open(core.about()["donate"]) if core.about()["donate"] else None,   # the page comes from about.json, never from the window
}


UI = core.HERE / "ui"
PAGES = pages(UI)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def reply(self, code, body, kind="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def json(self, value, code=200):
        self.reply(code, json.dumps(value).encode())

    def trusted(self, token):
        """Only this window may talk to the app, not other web pages."""
        host = self.headers.get("Host", "").split(":")[0]
        return host == "127.0.0.1" and secrets.compare_digest((token or "").encode(), TOKEN.encode())

    def do_GET(self):
        global last_seen
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            if not self.trusted(q.get("t") or self.headers.get("X-Token")):
                return self.reply(403, b"Open Clipwich from its shortcut.", "text/plain")
            if url.path == "/":
                page = (UI / "index.html").read_text(encoding="utf-8").replace("__TOKEN__", TOKEN)
                return self.reply(200, page.encode(), "text/html; charset=utf-8")
            if url.path == "/state":
                last_seen = time.time()
                return self.json({"downloads": downloads.items, "job": clipper.state, "queued": clipper.jobs.qsize(), "rev": clipper.rev,
                                  "video": clipper.current, "settings": settings, "groq": bool(groq.key()), "twitch": twitch.ready(), "update": update,
                                  "about": {**core.about(), "version": core.VERSION, "donate": bool(core.about()["donate"])}})
            if url.path in PAGES:
                kind = {".css": "text/css", ".js": "text/javascript", ".woff": "font/woff"}[PAGES[url.path].suffix]
                return self.reply(200, PAGES[url.path].read_bytes(), kind + "; charset=utf-8" * (kind != "font/woff"))
            if url.path == "/media" and allowed(q.get("path", "")):
                return self.media(Path(q["path"]))
            self.reply(404, b"Not found", "text/plain")
        except (ConnectionError, TimeoutError):
            pass

    def media(self, path):
        if not path.is_file():
            return self.reply(404, b"Not found", "text/plain")
        size, first, last = path.stat().st_size, 0, None
        m = re.match(r"bytes=(\d*)-(\d*)$", self.headers.get("Range", ""))
        if m and (m[1] or m[2]):
            first = int(m[1]) if m[1] else max(size - int(m[2]), 0)
            last = int(m[2]) if m[1] and m[2] else None
        last = size - 1 if last is None else min(last, size - 1)
        if first > last:
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{size}")
            self.send_header("Content-Length", "0")
            return self.end_headers()
        self.send_response(206 if m else 200)
        self.send_header("Content-Type", mimetypes.guess_type(path.name)[0] or "application/octet-stream")
        self.send_header("Accept-Ranges", "bytes")
        if m:
            self.send_header("Content-Range", f"bytes {first}-{last}/{size}")
        self.send_header("Content-Length", str(last - first + 1))
        self.end_headers()
        with open(path, "rb") as f:
            f.seek(first)
            left = last - first + 1
            while left > 0 and (chunk := f.read(min(1 << 18, left))):
                self.wfile.write(chunk)
                left -= len(chunk)

    def do_POST(self):
        global last_seen
        url = urlparse(self.path)
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if not self.trusted(self.headers.get("X-Token") or parse_qs(url.query).get("t", [""])[0]):
            return self.json({"error": "Open Clipwich from its shortcut."}, 403)
        name = url.path.removeprefix("/do/")
        if name == "bye":   # window closed or reloaded; a reload asks for /state again within seconds
            last_seen = time.time() - IDLE + 6
            return self.json({"ok": True})
        try:
            self.json({"ok": True, "value": ACTIONS[name](json.loads(body or b"{}"))})
        except ConnectionError:
            pass
        except (ValueError, KeyError, OSError, StopIteration) as e:
            self.json({"error": str(e) if isinstance(e, ValueError) else f"That didn't work ({type(e).__name__}: {e})"}, 400)


IDLE = 180   # browsers slow down a minimised window to one check a minute, so wait well past that


def show_window(url):
    if core.WINDOWS:
        for base in ("ProgramFiles(x86)", "ProgramFiles", "LocalAppData"):
            for exe in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe"):
                path = Path(os.environ.get(base, "")) / exe
                if path.exists():
                    subprocess.Popen([str(path), f"--app={url}", f"--user-data-dir={core.DATA / 'window'}",
                                      "--window-size=1360,900", "--no-first-run", "--no-default-browser-check"])
                    return
    webbrowser.open(url)


def main():
    server = ThreadingHTTPServer(("127.0.0.1", int(os.getenv("CLIPPER_PORT", 0))), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/?t={TOKEN}"
    if "--no-window" in sys.argv:
        print(url, flush=True)
    else:
        show_window(url)
        update_downloader()
    while time.time() - last_seen < IDLE:
        time.sleep(1)
    downloads.stop()
    clipper.cancel()


if __name__ == "__main__":
    main()
