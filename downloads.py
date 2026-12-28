"""Download queue: YouTube, Twitch and Instagram links through yt-dlp."""
import itertools, re, threading, time
from pathlib import Path
from urllib.parse import urlparse
import core

AT_ONCE = 3
SITES = {"YouTube": ("youtube.com", "youtu.be"), "Twitch": ("twitch.tv",), "Instagram": ("instagram.com",)}
FIELDS = ("downloaded_bytes", "total_bytes", "total_bytes_estimate", "speed", "eta")


def site_of(url):
    host = (urlparse(url).hostname or "").lower()
    for name, domains in SITES.items():
        if any(host == d or host.endswith("." + d) for d in domains):
            return name
    return None


def number(text):
    try:
        return float(text)
    except ValueError:
        return 0.0


def clock_seconds(text):
    total = 0.0
    for part in str(text).strip().split(":"):
        if not re.fullmatch(r"\s*\d+(\.\d*)?\s*", part):    # float() also takes "inf", "nan" and "-5"
            raise ValueError(f"not a time: {text}")
        total = total * 60 + float(part)
    return total


def explain(error):
    low = error.lower()
    if any(w in low for w in ("could not copy", "decrypt", "cookie database")):
        return "Couldn't read that browser's sign-in. Close the browser and retry, or use Firefox, which works most reliably."
    if any(w in low for w in ("log in", "login", "sign in", "cookies", "private", "subscriber")):
        return "This video needs an account. Sign in to the site in Firefox, then pick Firefox under Settings."
    if "javascript runtime" in low:
        return "Deno is missing, and YouTube needs it. Run setup.bat (or install-tools.bat) in the Clipwich folder."
    if any(w in low for w in ("getaddrinfo", "timed out", "connection")):
        return "The connection dropped. Check your internet and retry."
    return error.replace("ERROR: ", "")[:220] or "The download failed. Try updating the downloader in Settings."


class Queue:
    def __init__(self, settings, finished):
        self.items, self.settings, self.finished = [], settings, finished
        self.ids, self.procs = itertools.count(1), {}
        self.slots = threading.Semaphore(AT_ONCE)
        self.ready = threading.Event()   # cleared while yt-dlp is being updated
        self.ready.set()

    def add(self, text, start="", end="", opts=None):
        links = [w for w in re.split(r"\s+", text) if w.startswith(("http://", "https://"))]
        if not links:
            raise ValueError("Paste a link that starts with https://")
        for link in links:
            if not site_of(link):
                raise ValueError(f"That isn't a YouTube, Twitch or Instagram link: {link[:80]}")
        section = None
        if start or end:
            try:
                section = [clock_seconds(start or "0"), clock_seconds(end)]
            except ValueError:
                raise ValueError("Write the part as times, like 1:20:00 to 1:45:00")
            if section[1] <= section[0]:
                raise ValueError("The end time has to be after the start time")
        created = []
        for link in links:
            item = {"id": next(self.ids), "url": link, "site": site_of(link), "title": link, "status": "waiting",
                    "pct": 0, "speed": 0, "eta": 0, "done": 0, "total": 0, "path": "", "error": "", "section": section, "opts": opts or {}}
            self.items.insert(0, item)
            created.append(item)
            threading.Thread(target=self._work, args=(item,), daemon=True).start()
        return created

    def add_hot(self, url, section, info, backup):
        """One popular moment from the Trending tab."""
        item = {"id": next(self.ids), "url": url, "site": "Twitch", "title": info["title"], "status": "waiting", "pct": 0, "speed": 0, "eta": 0,
                "done": 0, "total": 0, "path": "", "error": "", "section": section, "opts": {}, "hot": info, "backup": backup}
        self.items.insert(0, item)
        threading.Thread(target=self._work, args=(item,), daemon=True).start()

    def find(self, id):
        return next(i for i in self.items if i["id"] == id)

    def cancel(self, id):
        item = self.find(id)
        if item["status"] in ("waiting", "starting", "downloading", "finishing"):
            item["status"] = "cancelled"
            core.kill(self.procs.get(id))

    def retry(self, id):
        item = self.find(id)
        if item["status"] in ("failed", "cancelled"):
            # a new item, because the cancelled one may still have a thread waiting for its turn
            again = {**item, "id": next(self.ids), "status": "waiting", "error": "", "pct": 0, "speed": 0, "eta": 0}
            self.items[self.items.index(item)] = item = again
            threading.Thread(target=self._work, args=(item,), daemon=True).start()

    def remove(self, id):
        self.cancel(id)
        self.items.remove(self.find(id))

    def busy(self):
        return any(i["status"] in ("waiting", "starting", "downloading", "finishing") for i in self.items)

    def stop(self):
        for proc in list(self.procs.values()):
            core.kill(proc)

    def command(self, item, split):
        s = {**self.settings, **item.get("opts", {})}   # a request may ask for its own quality
        height = "" if s["quality"] == "best" else f"res:{s['quality']},"
        name = "%(title).80B [%(id)s]" + (" %(section_start)d-%(section_end)d" if item["section"] else "") + ".%(ext)s"
        cmd = [core.PYTHON, "-m", "yt_dlp", "--ignore-config", "--no-playlist", "--newline", "--no-quiet", "--progress",
               "--progress-delta", "0.3", "--color", "no_color", "--windows-filenames", "--no-mtime",
               "-N", s["connections"], "--retries", "10", "--fragment-retries", "10",
               "-f", "bv*+ba/b", "-S", f"{height}vcodec:h264,acodec:aac", "--merge-output-format", "mp4",
               "-o", core.DOWNLOADS / name,
               "--progress-template", "download:@P|" + "|".join(f"%(progress.{f})s" for f in FIELDS) + "|%(info.format_id)s",
               "--print", "before_dl:@T|%(duration)s|%(format_id)s|%(title)s",
               "--print", "after_move:@F|%(filepath)s"]
        if split and item["site"] == "YouTube":  # cut the file into pieces so -N can fetch many at once
            cmd += ["--extractor-args", "youtube:formats=dashy"]
        if item["section"]:
            cmd += ["--download-sections", "*{}-{}".format(*item["section"])]
        if s["browser"] != "none":
            cmd += ["--cookies-from-browser", s["browser"]]
        return cmd + ["--", item["url"]]

    def _work(self, item):
        with self.slots:
            self.ready.wait()
            error = ""
            for split in ((True, False) if item["site"] == "YouTube" else (False,)):
                if item["status"] == "cancelled":
                    return
                error = self._attempt(item, split)
                if not error or item["status"] == "cancelled":
                    break
            if item["status"] == "cancelled":
                return
            if error and item.get("backup"):         # the stream was deleted or is private: take the finished clip
                item.update(url=item.pop("backup"), section=None, error="")
                item["hot"]["at"] = 0.0
                error = self._attempt(item, False)
                if item["status"] == "cancelled":
                    return
            if error:
                item.update(status="failed", error=explain(error), speed=0)
                return
            item.update(status="done", pct=100, speed=0, eta=0)
        self.finished(item)

    def _attempt(self, item, split):
        item.update(status="starting", pct=0)
        proc = self.procs[item["id"]] = core.start(self.command(item, split))
        if item["status"] == "cancelled":
            core.kill(proc)
        error, parts, seen, last = "", 1, [], (time.time(), 0)
        for line in proc.stdout:
            line = line.strip()
            if item["status"] == "cancelled":
                continue
            if line.startswith("@T|"):
                _, _, formats, title = line.split("|", 3)
                item["title"], parts = title, formats.count("+") + 1
            elif line.startswith("@P|"):
                *values, fmt = line[3:].split("|")
                done, total, guess, speed, eta = map(number, values)
                total = total or guess
                if fmt not in seen:
                    seen.append(fmt)
                part = min(done / total, 1) if total else 0
                # video and sound come one after the other; sound is the small one
                if parts > 1:
                    part = part * 0.92 if len(seen) == 1 else 0.92 + part * 0.08
                item.update(status="downloading", pct=max(item["pct"], round(part * 100, 1)),
                            speed=speed, eta=eta, done=done, total=total)
            elif "time=" in line and item["section"]:  # partial downloads go through ffmpeg
                at = re.search(r"time=(\d+:\d+:[\d.]+)", line)
                size = re.search(r"size=\s*(\d+)\s*[kK]i?B", line)
                if at and size:
                    now, done = time.time(), int(size.group(1)) * 1024
                    length = item["section"][1] - item["section"][0]
                    speed = (done - last[1]) / max(now - last[0], 0.1)
                    last = (now, done)
                    item.update(status="downloading", done=done, total=0, eta=0, speed=max(speed, 0),
                                pct=min(99, round(clock_seconds(at.group(1)) / length * 100, 1)))
            elif line.startswith("@F|"):
                item["path"] = line[3:]
            elif line.startswith("[Merger]"):
                item.update(status="finishing", speed=0)
            elif line.startswith("ERROR"):
                error = line
        code = proc.wait()
        self.procs.pop(item["id"], None)
        if code == 0 and item["path"] and Path(item["path"]).exists():
            return ""
        return error or "The downloader stopped without finishing. Try updating it in Settings."
