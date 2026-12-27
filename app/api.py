"""Clipwich API: send it a video or a link, get clips back. Start it with api.bat. Docs are in API.md."""
import argparse, json, mimetypes, queue, re, secrets, sys, tempfile, threading, time, uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

import core, downloads, engine

core.prepare()
VERSION = "1.0"
JOBS_DIR = core.DATA / "api" / "jobs"
KEY_FILE = core.DATA / "api_key.txt"
MAX_BODY = 64 * 1024
VIDEO_TYPES = (".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".ts")
ACTIVE = ("queued", "downloading", "analyzing", "exporting")
LIVE_DOWNLOAD = ("waiting", "starting", "downloading", "finishing")
CANCEL = "__cancelled__"
ENUMS = {"shape": ["9:16", "1:1", "16:9"], "layout": ["follow", "facecam", "blur"], "captions": ["highlight", "plain", "box", "none"],
         "color": list(engine.COLORS), "position": ["low", "middle", "high"], "whisper": ["small", "medium", "large-v3-turbo"],
         "quality": ["720", "1080", "1440", "best"], "look_for": list(engine.LOOK_FOR)}
STYLE = {"shape", "layout", "captions", "color", "position", "hook", "facecam"}
CREATE = {"url", "file", "from", "to", "export", "min_score", "look_for", "custom", "length", "count", "whisper", "model", "quality"} | STYLE
EXPORT = {"moments", "min_score"} | STYLE

JOBS, CANCELLED, PROCS = {}, set(), {}
LOCK = threading.RLock()
WORK = queue.Queue()
DQ = None
ARGS = None


class ApiError(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status, self.code = status, code


def bad(key, expected):
    raise ApiError(400, "invalid_field", f'"{key}" must be {expected}.')


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ------------------------------------------------------------------ checking what a request asks for
def number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def clean(key, v):
    if key in ENUMS:
        if v not in ENUMS[key]:
            bad(key, "one of: " + ", ".join(ENUMS[key]))
    elif key in ("hook", "export"):
        if type(v) is not bool:
            bad(key, "true or false")
    elif key == "count":
        if type(v) is not int or not 0 <= v <= 40:
            bad(key, "a whole number from 0 to 40 (0 means every good moment)")
    elif key == "min_score":
        if type(v) is not int or not 0 <= v <= 100:
            bad(key, "a whole number from 0 to 100")
    elif key == "length":
        m = re.fullmatch(r"(\d{1,3})-(\d{1,3})", v) if isinstance(v, str) else None
        if not m or not 5 <= int(m[1]) < int(m[2]) <= 180:
            bad(key, 'seconds like "30-60" (each from 5 to 180)')
    elif key == "custom":
        if not isinstance(v, str) or len(v) > 300:
            bad(key, "text of up to 300 characters")
    elif key == "model":
        if not isinstance(v, str) or not re.fullmatch(r"[A-Za-z0-9][\w.:/-]{0,63}", v):
            bad(key, 'an Ollama model name like "qwen3:14b"')
    elif key == "facecam":
        ok = isinstance(v, list) and len(v) == 4 and all(number(n) and 0 <= n <= 1 for n in v)
        if not ok or v[2] <= 0 or v[3] <= 0 or v[0] + v[2] > 1.001 or v[1] + v[3] > 1.001:
            bad(key, "[x, y, width, height] as fractions of the picture, from 0 to 1, inside the frame")
        return [round(float(n), 4) for n in v]
    return v


def parse(body, allowed):
    unknown = sorted(set(body) - allowed)
    if unknown:
        raise ApiError(400, "unknown_field", f"Unknown field: {', '.join(unknown)}. API.md lists what you can send.")
    return {k: clean(k, v) for k, v in body.items() if k not in ("url", "file", "from", "to", "moments")}


def saved_settings(over=None):
    """Your own downloads, speech and AI choices from the app; the look of the clips comes from the request."""
    saved = core.read_json(core.DATA / "settings.json", {}) or {}
    s = dict(core.DEFAULTS)
    for k in ("model", "whisper", "quality", "connections", "browser"):
        if k in saved and type(saved[k]) is type(s[k]):
            s[k] = saved[k]
    s.update(over or {})
    return s


# ------------------------------------------------------------------ jobs
def save(job):
    core.write_json(JOBS_DIR / f"{job['id']}.json", job)


def change(job, quiet=False, **kw):
    with LOCK:
        job.update(kw, updated=now())
        if not quiet or time.time() - job.get("_saved", 0) > 2:
            job["_saved"] = time.time()
            save(job)


def finish_cancel(job):
    change(job, status="cancelled", stage="", text="Cancelled")


def moment(i, m):
    return {"index": i, "start": m["start"], "end": m["end"], "duration": round(m["end"] - m["start"], 2), "type": m.get("type", "interesting"),
            "title": m.get("title", ""), "hook": m.get("hook", ""), "reason": m.get("reason", ""), "score": m.get("score", 0), "text": m.get("text", "")}


def view(job):
    with LOCK:
        out = {k: job.get(k) for k in ("id", "status", "stage", "pct", "text", "error", "created", "updated", "title", "source", "options", "note", "download")}
        out["moments"] = job["moments"]
        out["clips"] = []
        for n, c in enumerate(job["clips"]):
            base = f"/v1/jobs/{job['id']}/clips/{n}"
            size = Path(c["path"]).stat().st_size if Path(c["path"]).exists() else 0
            out["clips"].append({**{k: c[k] for k in ("index", "title", "start", "end", "type", "path")}, "size": size, "video": base + "/video",
                                 "thumbnail": base + "/thumbnail" if c.get("thumbnail") else None, "post_text": base + "/text" if c.get("post_text") else None})
        return json.loads(json.dumps(out))


def run_engine(job, task, **extra):
    """Run engine.py for this job. Returns "" when it worked, CANCEL when stopped, otherwise what went wrong."""
    payload = {"task": task, "video": job["video"], "settings": job["settings"], **extra}
    with tempfile.TemporaryDirectory() as tmp:
        file = Path(tmp) / "job.json"
        core.write_json(file, payload)
        proc = PROCS[job["id"]] = core.start([core.PYTHON, "-u", core.HERE / "engine.py", file], cwd=core.HERE)
        if job["id"] in CANCELLED:
            core.kill(proc)
        tail = []
        for line in proc.stdout:
            line = line.rstrip()
            if line.startswith("@{"):
                try:
                    data = json.loads(line[1:])
                except ValueError:
                    continue
                if "pct" in data:
                    change(job, quiet=True, pct=data["pct"], text=data.get("text", job["text"]))
            elif line and not core.NOISE.search(line):
                tail = (tail + [line])[-60:]
        code = proc.wait()
        PROCS.pop(job["id"], None)
    if job["id"] in CANCELLED:
        return CANCEL
    if code:
        lines = [l for l in tail if l.startswith("ERROR")] or [l for l in tail if "error" in l.lower()] or tail or ["The clipping engine stopped unexpectedly."]
        return lines[-1].replace("ERROR: ", "")
    return ""


def fetch(job):
    """Download the link. Returns True when the video is on disk."""
    src = job["source"]
    DQ.settings.update(saved_settings())
    if job["id"] in CANCELLED:
        finish_cancel(job)
        return False
    change(job, status="downloading", stage="download", pct=0, text="Starting the download")
    item = DQ.add(src["url"], src.get("from", ""), src.get("to", ""), {"quality": job["settings"]["quality"]})[0]
    while item["status"] in LIVE_DOWNLOAD:
        if job["id"] in CANCELLED:
            DQ.cancel(item["id"])
            break
        speed = item["speed"]
        info = {"pct": item["pct"], "speed_bytes_per_second": int(speed), "seconds_left": int(item["eta"]), "downloaded_bytes": int(item["done"]), "total_bytes": int(item["total"])}
        change(job, quiet=True, pct=item["pct"], title=item["title"], download=info,
               text=f"Downloading {item['pct']:.0f}%" + (f" at {speed / 1e6:.1f} MB/s" if speed else ""))
        time.sleep(0.4)
    status, path, error, title = item["status"], item["path"], item["error"], item["title"]
    DQ.remove(item["id"])
    if job["id"] in CANCELLED or status == "cancelled":
        finish_cancel(job)
        return False
    if status != "done":
        change(job, status="failed", stage="", text="Download failed", error=error or "The download failed.")
        return False
    change(job, video=path, title=title, pct=100, text="Downloaded")
    return True


def find(job):
    change(job, status="analyzing", stage="analyze", pct=0, text="Starting")
    err = run_engine(job, "find")
    if err == CANCEL:
        finish_cancel(job)
        return False
    if err:
        change(job, status="failed", stage="", text="Couldn't find moments", error=err)
        return False
    proj = core.read_json(core.project_file(job["video"]), {}) or {}
    change(job, moments=[moment(i, m) for i, m in enumerate(proj.get("moments", []))], duration=proj.get("duration", 0), note=proj.get("note", ""))
    return True


def choose(job, selection):
    base = job["moments"]
    if selection is None:
        low = job.get("min_score")
        return [dict(m) for m in base if low is None or m["score"] >= low]
    chosen = []
    for s in selection:
        m = dict(base[s["index"]])
        m.update({k: s[k] for k in ("start", "end", "title", "hook") if k in s})
        chosen.append(m)
    return chosen


def export(job, selection):
    clips = choose(job, selection)
    if not clips:
        change(job, status="done", stage="", pct=100, text="Done", clips=[], note="No moment passed the min_score filter, so nothing was exported.")
        return
    change(job, status="exporting", stage="export", pct=0, text="Starting", error="", clips=[])
    proj = core.read_json(core.project_file(job["video"]), {}) or {}
    err = run_engine(job, "export", clips=[{k: c.get(k) for k in ("start", "end", "title", "hook", "type", "mood", "music", "mix") if k in c} for c in clips],
                     facecam=job.get("facecam") or proj.get("facecam"))
    if err == CANCEL:
        finish_cancel(job)
        return
    folder = core.CLIPS / engine.safe(Path(job["video"]).stem)
    made = []
    for c in clips:
        out = folder / f"{engine.safe(c.get('title', 'clip'))} {int(c['start'])}s.mp4"
        if out.exists():
            made.append({"index": c["index"], "title": c.get("title", ""), "start": c["start"], "end": c["end"], "type": c.get("type", "interesting"), "path": str(out),
                         "thumbnail": str(out.with_suffix(".jpg")) if out.with_suffix(".jpg").exists() else "",
                         "post_text": str(out.with_suffix(".txt")) if out.with_suffix(".txt").exists() else ""})
    if err:
        change(job, status="failed", stage="", text="Some clips couldn't be exported" if made else "Export failed", error=err, clips=made)
    else:
        change(job, status="done", stage="", pct=100, text="Done", clips=made)


def pipeline(job):
    try:
        if job["source"].get("url") and not fetch(job):
            return
        if job["id"] in CANCELLED:
            return finish_cancel(job)
        WORK.put((job["id"], "find", None))
    except Exception as e:
        change(job, status="failed", stage="", error=f"Something went wrong inside the API: {e}")


def worker():
    """One clipping job at a time, because they all want the graphics card."""
    while True:
        job_id, step, selection = WORK.get()
        job = JOBS.get(job_id)
        if job is None:
            continue
        if job_id in CANCELLED:
            finish_cancel(job)
            continue
        try:
            if step == "find":
                if not find(job):
                    continue
                if job["export"]:
                    export(job, None)
                else:
                    change(job, status="ready", stage="", pct=100, text="Moments found. Export the ones you want.")
            else:
                export(job, selection)
        except Exception as e:
            change(job, status="failed", stage="", error=f"Something went wrong inside the API: {e}")


def create(body):
    opts = parse(body, CREATE)
    url, file = body.get("url"), body.get("file")
    if (url is None) == (file is None):
        raise ApiError(400, "source_required", 'Send either "url" or "file", but not both.')
    source = {}
    if url is not None:
        if not isinstance(url, str) or not downloads.site_of(url) or " " in url.strip():
            raise ApiError(400, "invalid_url", '"url" must be one YouTube, Twitch or Instagram link.')
        source["url"] = url.strip()
        if "from" in body or "to" in body:
            try:
                a, b = body.get("from"), body.get("to")
                if not isinstance(a, str) or not isinstance(b, str):
                    raise ValueError
                start, end = downloads.clock_seconds(a), downloads.clock_seconds(b)
            except ValueError:
                raise ApiError(400, "invalid_field", '"from" and "to" go together, as times like "1:20:00".')
            if end <= start:
                raise ApiError(400, "invalid_field", '"to" must be after "from".')
            source.update({"from": a, "to": b})
    else:
        p = Path(file) if isinstance(file, str) else None
        if p is None or not p.is_absolute():
            bad("file", "a full path on this computer, like C:/Videos/stream.mp4")
        if not p.is_file() or p.suffix.lower() not in VIDEO_TYPES:
            raise ApiError(400, "file_not_found", "That file doesn't exist or isn't a video this app can open.")
        if "from" in body or "to" in body:
            raise ApiError(400, "invalid_field", '"from" and "to" only work with a "url". For a file, trim the moments instead.')
        source["file"] = str(p.resolve())
    job = {"id": "job_" + uuid.uuid4().hex[:12], "status": "queued", "stage": "", "pct": 0, "text": "Waiting for its turn", "error": "", "created": now(), "updated": now(),
           "title": Path(file).name if file else "", "source": source, "options": {k: v for k, v in body.items() if k not in ("url", "file", "from", "to")},
           "settings": saved_settings({k: v for k, v in opts.items() if k not in ("export", "min_score", "facecam")}), "export": opts.get("export", True),
           "min_score": opts.get("min_score"), "facecam": opts.get("facecam"), "video": source.get("file", ""), "duration": 0, "note": "", "moments": [], "clips": [], "download": None}
    with LOCK:
        JOBS[job["id"]] = job
        save(job)
    threading.Thread(target=pipeline, args=(job,), daemon=True).start()
    return job


def start_export(job, body):
    style = parse(body, EXPORT)
    with LOCK:
        if job["status"] in ACTIVE:
            raise ApiError(409, "busy", "This job is still working. Wait until its status is ready, done, failed or cancelled.")
        if not job["moments"] or not Path(job["video"]).exists():
            raise ApiError(409, "nothing_to_export", "This job has no moments to export, or its video is gone.")
        picks = None
        if "moments" in body:
            raw = body["moments"]
            if not isinstance(raw, list) or not raw:
                bad("moments", "a list of moment numbers, or objects like {\"index\": 0, \"start\": 12.5, \"end\": 40}")
            picks = []
            for r in raw:
                r = {"index": r} if type(r) is int else r
                if not isinstance(r, dict) or type(r.get("index")) is not int or not 0 <= r["index"] < len(job["moments"]):
                    bad("moments", f"made of moment numbers from 0 to {len(job['moments']) - 1}")
                pick = {"index": r["index"]}
                for k in ("start", "end"):
                    if k in r:
                        if not number(r[k]) or r[k] < 0:
                            bad("moments", f'objects whose "{k}" is a number of seconds')
                        pick[k] = float(r[k])
                for k, limit in (("title", 120), ("hook", 60)):
                    if k in r:
                        if not isinstance(r[k], str) or len(r[k]) > limit:
                            bad("moments", f'objects whose "{k}" is text of up to {limit} characters')
                        pick[k] = r[k]
                m = job["moments"][pick["index"]]
                a, b = pick.get("start", m["start"]), pick.get("end", m["end"])
                if b <= a or (job["duration"] and b > job["duration"] + 1):
                    raise ApiError(400, "invalid_field", f"Moment {pick['index']}: the end has to be after the start and inside the video.")
                picks.append(pick)
        job["settings"].update({k: v for k, v in style.items() if k not in ("min_score", "facecam")})
        if "facecam" in style:
            job["facecam"] = style["facecam"]
        job["min_score"] = style.get("min_score", job.get("min_score")) if picks is None else None
        CANCELLED.discard(job["id"])
        change(job, status="queued", stage="", pct=0, text="Waiting for its turn", error="")
    WORK.put((job["id"], "export", picks))


def cancel(job):
    CANCELLED.add(job["id"])
    core.kill(PROCS.get(job["id"]))
    if job["status"] == "queued":
        finish_cancel(job)


# ------------------------------------------------------------------ the web service
class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def send(self, code, body, kind="application/json", more=None):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (more or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def json(self, value, code=200):
        self.send(code, json.dumps(value).encode())

    def error(self, e):
        self.send(e.status, json.dumps({"error": {"code": e.code, "message": str(e)}}).encode(),
                  more={"WWW-Authenticate": "Bearer"} if e.status == 401 else None)

    def allowed(self):
        if ARGS.host not in ("127.0.0.1", "localhost"):
            return True
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
        return host in ("127.0.0.1", "localhost", "::1")

    def signed_in(self):
        auth = self.headers.get("Authorization", "")
        given = auth[7:].strip() if auth[:7].lower() == "bearer " else (self.headers.get("X-API-Key") or "").strip()
        return secrets.compare_digest(given.encode(), KEY.encode())

    def body(self):
        size = int(self.headers.get("Content-Length") or 0)
        if size > MAX_BODY:
            self.close_connection = True
            raise ApiError(413, "too_large", "The request is too big.")
        raw = self.rfile.read(size) if size else b""
        if not raw.strip():
            return {}
        try:
            data = json.loads(raw)
        except ValueError:
            raise ApiError(400, "invalid_json", "The body isn't valid JSON.")
        if not isinstance(data, dict):
            raise ApiError(400, "invalid_json", "The body has to be a JSON object.")
        return data

    def find_job(self, id):
        job = JOBS.get(id)
        if not job:
            raise ApiError(404, "not_found", "There's no job with that id.")
        return job

    def route(self, method):
        try:
            if not self.allowed():
                raise ApiError(403, "bad_host", "Reach the API at 127.0.0.1 or localhost.")
            path = urlparse(self.path).path.rstrip("/") or "/"
            body = self.body() if method != "GET" else {}
            if path in ("/", "/v1/health"):
                return self.json({"name": "Clipwich API", "version": VERSION, "busy": bool(PROCS) or WORK.qsize() > 0, "docs": "API.md"})
            if not self.signed_in():
                raise ApiError(401, "unauthorized", "Send your key as: Authorization: Bearer <key>. api.bat shows it.")
            if path == "/v1/jobs":
                if method == "POST":
                    return self.json(view(create(body)), 202)
                if method == "GET":
                    limit = min(max(int((parse_qs(urlparse(self.path).query).get("limit") or ["50"])[0] or 50), 1), 200)
                    jobs = sorted(JOBS.values(), key=lambda j: j["created"], reverse=True)[:limit]
                    return self.json({"jobs": [{k: j[k] for k in ("id", "status", "text", "created", "title", "source")} for j in jobs]})
            m = re.fullmatch(r"/v1/jobs/(job_[0-9a-f]{12})", path)
            if m:
                job = self.find_job(m[1])
                if method == "GET":
                    return self.json(view(job))
                if method == "DELETE":
                    if job["status"] in ACTIVE:
                        cancel(job)
                    else:
                        with LOCK:
                            JOBS.pop(job["id"], None)
                            (JOBS_DIR / f"{job['id']}.json").unlink(missing_ok=True)
                    return self.json(view(job))
            m = re.fullmatch(r"/v1/jobs/(job_[0-9a-f]{12})/export", path)
            if m and method == "POST":
                job = self.find_job(m[1])
                start_export(job, body)
                return self.json(view(job), 202)
            m = re.fullmatch(r"/v1/jobs/(job_[0-9a-f]{12})/clips/(\d+)/(video|thumbnail|text)", path)
            if m and method == "GET":
                job = self.find_job(m[1])
                n = int(m[2])
                if n >= len(job["clips"]):
                    raise ApiError(404, "not_found", "There's no clip with that number.")
                clip = job["clips"][n]
                return self.file(Path(clip[{"video": "path", "thumbnail": "thumbnail", "text": "post_text"}[m[3]]] or "."), m[3])
            raise ApiError(404, "not_found", "There's no such address. API.md lists them.")
        except ApiError as e:
            self.error(e)
        except (ConnectionError, TimeoutError):
            pass
        except Exception as e:
            self.error(ApiError(500, "server_error", f"Something went wrong inside the API: {e}"))

    def file(self, path, kind):
        if not path.is_file():
            raise ApiError(404, "not_found", "That file is gone from the disk.")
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
        self.send_header("Content-Type", "text/plain; charset=utf-8" if kind == "text" else mimetypes.guess_type(path.name)[0] or "application/octet-stream")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Disposition", f"inline; filename*=UTF-8''{quote(path.name)}")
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

    def do_GET(self):
        self.route("GET")

    def do_POST(self):
        self.route("POST")

    def do_DELETE(self):
        self.route("DELETE")


def api_key(rotate=False):
    if not rotate and KEY_FILE.exists():
        key = KEY_FILE.read_text(encoding="utf-8").strip()
        if key.startswith("mc_") and len(key) > 20:
            return key
    key = "mc_" + secrets.token_urlsafe(32)
    KEY_FILE.write_text(key, encoding="utf-8")
    try:
        KEY_FILE.chmod(0o600)
    except OSError:
        pass
    return key


def load_jobs():
    JOBS_DIR.mkdir(parents=True, exist_ok=True)
    files = sorted(JOBS_DIR.glob("job_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for f in files[:200]:
        job = core.read_json(f)
        if isinstance(job, dict) and "id" in job and "moments" in job:
            if job["status"] in ACTIVE:
                job.update(status="failed", stage="", text="Interrupted", error="The API was restarted while this job was running.")
            JOBS[job["id"]] = job
    for f in files[200:]:
        f.unlink(missing_ok=True)


def refresh_downloader():
    """Sites change often, so a fresh yt-dlp keeps downloads working. Checked once a day."""
    mark = core.DATA / "updated"
    if mark.exists() and time.time() - mark.stat().st_mtime < 86400:
        return
    DQ.ready.clear()

    def work():
        try:
            if core.run([core.PYTHON, "-m", "pip", "install", "-U", "--disable-pip-version-check", "yt-dlp[default,curl-cffi]"]).returncode == 0:
                mark.touch()
        finally:
            DQ.ready.set()
    threading.Thread(target=work, daemon=True).start()


def main():
    global ARGS, KEY, DQ
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--host", default="127.0.0.1", help="127.0.0.1 keeps it on this computer; 0.0.0.0 opens it to your network")
    ap.add_argument("--port", type=int, default=int(__import__("os").getenv("CLIPPER_API_PORT") or 8765))
    ap.add_argument("--new-key", action="store_true", help="make a new key and stop using the old one")
    ARGS = ap.parse_args()
    KEY = api_key(ARGS.new_key)
    DQ = downloads.Queue(saved_settings(), lambda item: None)
    load_jobs()
    threading.Thread(target=worker, daemon=True).start()
    try:
        server = ThreadingHTTPServer((ARGS.host, ARGS.port), Handler)
    except OSError as e:
        sys.exit(f"Port {ARGS.port} is already in use ({e}). Is the API already running? Or choose another port with --port 8766.")
    server.daemon_threads = True
    refresh_downloader()
    print(f"\nClipwich API is running.\n  Address  http://{'127.0.0.1' if ARGS.host == '0.0.0.0' else ARGS.host}:{ARGS.port}\n  API key  {KEY}\n  Docs     API.md\n")
    if ARGS.host not in ("127.0.0.1", "localhost"):
        print("  Warning: other devices on your network can reach this. They still need the key, but the connection isn't encrypted.\n")
    print("Leave this window open. Press Ctrl+C to stop.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        DQ.stop()
        for proc in list(PROCS.values()):
            core.kill(proc)


KEY = ""
if __name__ == "__main__":
    main()
