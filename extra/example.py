"""Send a link or a video file to the Clipwich API and save the clips it makes.
    python example.py https://www.twitch.tv/videos/123456789
    python example.py C:/Videos/stream.mp4
Start "Start API.bat" first. Needs only Python; the key is read from the file the API made."""
import json, os, sys, time, urllib.request
from pathlib import Path

BASE = os.getenv("CLIPPER_API", "http://127.0.0.1:8765")
DATA = Path(os.getenv("CLIPPER_DATA") or Path(os.getenv("LOCALAPPDATA") or Path.home() / ".local/share") / "MyClipper")
if len(sys.argv) < 2:
    sys.exit(__doc__)
try:
    KEY = os.getenv("CLIPPER_API_KEY") or (DATA / "api_key.txt").read_text(encoding="utf-8").strip()
except OSError:
    sys.exit('No API key found. Start "Start API.bat" once, so it can make one.')


def call(method, path, body=None):
    req = urllib.request.Request(BASE + path, json.dumps(body).encode() if body is not None else None,
                                {"Authorization": "Bearer " + KEY, "Content-Type": "application/json"}, method=method)
    with urllib.request.urlopen(req) as r:
        return json.load(r)


def save(path, to):
    req = urllib.request.Request(BASE + path, headers={"Authorization": "Bearer " + KEY})
    with urllib.request.urlopen(req) as r, open(to, "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)


source = sys.argv[1]
try:
    job = call("POST", "/v1/jobs", {"url": source} if source.startswith("http") else {"file": str(Path(source).resolve())}
               | {"look_for": "Everything", "count": 5, "shape": "9:16", "captions": "highlight"})
except OSError as e:
    sys.exit(f"Couldn't reach the API at {BASE}. Is Start API.bat running? ({e})")
print("Started", job["id"])
while job["status"] in ("queued", "downloading", "analyzing", "exporting"):
    time.sleep(2)
    job = call("GET", "/v1/jobs/" + job["id"])
    print(f"  {job['status']:<12}{job['pct']:>5.0f}%  {job['text']}")
if job["status"] != "done":
    sys.exit(f"{job['status']}: {job['error'] or job['text']}")
out = Path("clips_from_api")
out.mkdir(exist_ok=True)
for n, clip in enumerate(job["clips"]):
    target = out / f"{n + 1:02d} {clip['title'][:50].replace('/', '-')}.mp4".replace(":", "").replace("?", "")
    save(clip["video"], target)
    print("Saved", target, f"({clip['type']}, {clip['end'] - clip['start']:.0f} s)")
