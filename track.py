"""Follows the streamer through a clip, even when the face cam jumps to another corner, changes size or disappears.

Two small AI models work together on this computer: YuNet finds every face in the picture, and SFace tells which of
them is the streamer, so faces of game characters or guests are ignored. Nothing about a face is saved."""
import subprocess, threading
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import core, engine
from engine import log

FACE_ID = "https://github.com/opencv/opencv_zoo/raw/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx"
RATE, WIDTH = 5, 1280              # pictures checked per second, and how wide they are
SAME = 0.36                        # how alike two faces must be to count as one person (SFace's own advice)
AROUND = (0.9, 0.6, 2.8, 2.4)      # a face cam reaches this many face sizes left and above, and is this wide and high
LOCK, KNOWN, BUSY = threading.Lock(), {}, {}


def frames(video, begin, seconds, rate, width, size):
    """Pictures from the video with their time from `begin`, on the same clock the export uses."""
    height = int(width * size[1] / size[0]) // 2 * 2
    proc = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-ss", str(begin), "-t", str(seconds), "-i", str(video), "-an", "-vf",
                             f"fps={rate},scale={width}:{height}", "-pix_fmt", "bgr24", "-f", "rawvideo", "-"],
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, creationflags=core.NOWIN)
    n, count = width * height * 3, 0
    try:
        while len(raw := proc.stdout.read(n)) == n:
            yield count / rate, np.frombuffer(raw, np.uint8).reshape(height, width, 3)
            count += 1
    finally:
        proc.stdout.close()
        if proc.poll() is None:
            proc.kill()
        proc.wait()


class Eyes:
    """Every face in a picture as ((x, y, w, h) in fractions of the picture, fingerprint or None)."""
    def __init__(self):
        import cv2
        self.cv2, self.id, self.find = cv2, None, engine.Faces()
        if self.find.net:
            path = core.DATA / "sface.onnx"
            try:
                with LOCK:
                    if not path.exists():
                        engine.fetch(FACE_ID, path, "Getting the face recognition model")
                self.id = cv2.FaceRecognizerSF.create(str(path), "")
            except Exception as e:
                log(f"Tracking without face recognition: {str(e)[:120]}")

    def __call__(self, frame, trust=None):
        """trust: where the streamer was a moment ago, if nothing moved there. A face still in that spot needs no second look."""
        H, W = frame.shape[:2]
        if not self.find.net:
            return [(f, None) for f in self.find(frame)]
        self.find.net.setInputSize((W, H))
        _, rows = self.find.net.detect(frame)
        out, rows = [], rows if rows is not None else []
        if trust and sum(near((r[0] / W, r[1] / H, r[2] / W, r[3] / H), trust) for r in rows) != 1:
            trust = None
        for r in rows:
            x, y, w, h = (float(v) for v in r[:4])
            print_ = None
            if self.id and w >= 24 and not trust:
                v = self.id.feature(self.id.alignCrop(frame, r)).flatten().astype(np.float32)
                print_ = v / max(float(np.linalg.norm(v)), 1e-6)
            out.append(((x / W, y / H, w / W, h / H), print_))
        return out


def inside(face, box):
    x, y = face[0] + face[2] / 2, face[1] + face[3] / 2
    return box[0] <= x <= box[0] + box[2] and box[1] <= y <= box[1] + box[3]


def moments(video, size, duration, count=48):
    """Single pictures spread over the whole video."""
    if duration <= 180:                             # short: one pass is quicker than jumping around
        for _, frame in frames(video, 0, duration, count / max(duration, 1), WIDTH, size):
            yield frame
        return

    def one(i):
        return next((f for _, f in frames(video, duration * (i + 0.5) / count, 0.5, 2, WIDTH, size)), None)
    with ThreadPoolExecutor(6) as pool:
        for first in range(0, count, 12):           # a dozen at a time, so they don't all sit in memory
            yield from (f for f in pool.map(one, range(first, min(first + 12, count))) if f is not None)


def learn(video, size, duration, marked, eyes):
    """Clips of one stream are made side by side: only the first one has to find out who the streamer is."""
    key = (str(video), tuple(marked or ()))
    with LOCK:
        turn = BUSY.setdefault(key, threading.Lock())
    with turn:
        if key not in KNOWN:
            KNOWN[key] = recognise(video, size, duration, marked, eyes)
        return KNOWN[key]


def recognise(video, size, duration, marked, eyes):
    """Who is the streamer? The person seen at the most moments of the whole video, or in the box that was marked."""
    people = []                                     # [fingerprints, moments seen, moments seen in the box, faces in the box, all faces]
    for frame in moments(video, size, duration):
        seen = set()
        for face, mark in eyes(frame):
            if mark is None:
                continue
            alike = [max(float(mark @ m) for m in p[0]) for p in people]
            k = int(np.argmax(alike)) if alike and max(alike) > SAME else len(people)
            if k == len(people):
                people.append([[], 0, 0, [], []])
            p = people[k]
            if len(p[0]) < 12:
                p[0].append(mark)
            if k not in seen:
                seen.add(k)
                p[1] += 1 + (0.7 if any(near(face, f) for f in p[4]) else 0)   # a cam sits still, game characters walk about
                p[4].append(face)
                if marked and inside(face, marked):
                    p[2] += 1
                    p[3].append(face)
    best = max(people, key=lambda p: (p[2] * 2 + p[1]), default=None)
    who = {"marks": best[0] if best and best[1] >= 2 else [], "around": AROUND}
    if best and len(best[3]) >= 2:                  # keep the margins the person drew around the face
        x, y, w, h = np.median(np.array(best[3]), axis=0)
        bx, by, bw, bh = marked
        around = ((x - bx) / w, (y - by) / h, bw / w, bh / h)
        if 1 < around[2] < 9 and 1 < around[3] < 9:
            who["around"] = around
    return who


def near(face, home):
    """Is this the same spot, or only a head moving inside the same face cam?"""
    return (abs(face[0] + face[2] / 2 - home[0] - home[2] / 2) < 1.2 * home[2] and
            abs(face[1] + face[3] / 2 - home[1] - home[3] / 2) < 1.2 * home[3] and 0.58 < face[3] / home[3] < 1.72)


def pick(faces, marks, last):
    """The streamer's face in one picture, or None."""
    if marks:
        sure = [(max(float(mark @ m) for m in marks), face) for face, mark in faces if mark is not None]
        if sure and max(sure, key=lambda s: s[0])[0] > SAME:
            return max(sure, key=lambda s: s[0])[1]
        close = [face for face, _ in faces if last and near(face, last)]     # turned away: same place is good enough
    else:
        close = [face for face, _ in faces if last and near(face, last)] or [f for f, _ in faces if 0.02 < f[2]]
    return max(close, key=lambda f: f[2] * f[3], default=None)


def frame_of(face, around):
    x, y, w, h = face
    left, top = max(0.0, x - w * around[0]), max(0.0, y - h * around[1])
    return [round(float(v), 4) for v in (left, top, min(w * around[2], 1 - left), min(h * around[3], 1 - top))]


def body(frame, face):
    """The streamer's shoulders, right under the face. Some cams have the background cut out, so only the person is a safe sign."""
    H, W = frame.shape[:2]
    x, y, w, h = face
    left, right = int(max(0, x - w * 0.1) * W), int(min(1, x + w * 1.1) * W)
    top, low = int(min(0.96, y + h * 1.08) * H), int(min(1, y + h * 1.42) * H)
    part = frame[top:max(low, top + 8), left:max(right, left + 8)].mean(2)
    rows, cols = np.linspace(0, part.shape[0] - 1, 16).astype(int), np.linspace(0, part.shape[1] - 1, 24).astype(int)
    return part[np.ix_(rows, cols)].astype(np.float32)


def vanished(video, begin, t, size, face):
    """Did the shoulders disappear from one frame to the next? People move gradually, a cam that is switched off doesn't."""
    last, jumps = None, []
    for _, frame in frames(video, begin + max(0, t - 1.5 / RATE), 1.7 / RATE, 60, 640, size):
        now = body(frame, face)
        if last is not None:
            jumps.append(float(np.abs(now - last).mean()))
        last = now
    jumps = sorted(j for j in jumps if j > 0.2)        # a 30 fps video shows every frame twice
    usual = jumps[len(jumps) // 2] if len(jumps) > 2 else 1.0
    return bool(jumps) and jumps[-1] > 10 and jumps[-1] > 4 * (usual + 0.5)


def stays(seen, length):
    """Turn single sightings into stretches: [{"from", "to", "home"}], home None while no cam is on screen.
    seen = [(time, face or None, cam still there)]"""
    out, away = [], []
    cur = None
    for t, face, still in seen:
        if cur is None:
            cur = {"from": 0.0, "home": face, "faces": [face] if face else []}
            continue
        if face and cur["home"] and near(face, cur["home"]):
            cur["faces"].append(face)
            cur["home"] = tuple(np.median(np.array(cur["faces"][-25:]), axis=0))
            away = []
            continue
        if not face and (not cur["home"] or still):  # hidden behind a hand, looking down...: nothing changed
            if away and t - away[-1][0] > 0.7:       # one missed picture doesn't undo a sighting elsewhere
                away = []
            continue
        if away and ((face is None) != (away[-1][1] is None) or face and not near(face, away[-1][1])):
            away = []
        away.append((t, face))
        if len(away) >= (3 if face else 6):          # really somewhere else, not one wrong sighting
            out.append(cur)
            cur = {"from": away[0][0], "home": face, "faces": [f for _, f in away if f]}
            if face:
                cur["home"] = tuple(np.median(np.array(cur["faces"]), axis=0))
            away = []
    if cur is None:
        return []
    out.append(cur)
    merged = []
    for s in out:                                    # too short to be worth a cut
        s["to"] = length
        if merged:
            merged[-1]["to"] = s["from"]
            if merged[-1]["to"] - merged[-1]["from"] < 1:
                s["from"] = merged.pop()["from"]
        if merged and (s["home"] is None) == (merged[-1]["home"] is None) and (s["home"] is None or near(s["home"], merged[-1]["home"])):
            merged[-1]["to"] = length
            continue
        merged.append(s)
    return merged


def exact_moment(video, begin, t, size, old, new):
    """The very frame where the cam jumped. Where it was, the first big change counts; where it lands, the last one,
    because the game may move wildly there before, but a person sits fairly still after."""
    first, last, found = max(0.0, t - 1.5), None, []
    for at, frame in frames(video, begin + first, t - first + 0.25, 60, 640, size):
        now = [body(frame, h) if h else None for h in (old, new)]
        if last:
            found.append((first + at, *(float(np.abs(n - l).mean()) if n is not None else 0.0 for n, l in zip(now, last))))
        last = now
    spots = []
    for k, home in ((1, old), (2, new)):
        most = max((f[k] for f in found), default=0)
        if home and most > 10:
            spots.append([f[0] for f in found if f[k] > most / 2][0 if k == 1 else -1])
    if not spots:
        return t
    return (spots[0] if old else spots[-1]) - 0.012      # just before it, so the new frame gets the new framing


def follow(video, begin, length, size, marked, duration):
    """What to show when: [{"from", "to", "mode": "cam" | "full" | "none", "box", "faces"}], or [] if no streamer was found."""
    eyes = Eyes()
    who = learn(video, size, duration, marked, eyes)
    seen, last, shoulders, home, gone, faces, checked = [], None, None, None, False, [], -9.0
    skipped = True
    for t, frame in frames(video, begin, length, RATE, WIDTH, size):
        calm = home is not None and not gone and faces and t - faces[-1][0] < 0.5 and float(np.abs(body(frame, home) - shoulders).mean()) < 8
        if calm and not skipped:                    # nothing moved: every second picture is enough
            skipped, shoulders = True, body(frame, home)
            seen.append((t, last, True))
            continue
        skipped = False
        sure = calm and t - checked < 2             # but look properly who it is every two seconds
        if not sure:
            checked = t
        face = pick(eyes(frame, last if sure else None), who["marks"], last)
        if face:
            if home is None or not near(face, home):
                home = face
            last, gone = face, False
            faces.append((t, face))
        if home is not None:
            now = body(frame, home)
            if not face and not gone and float(np.abs(now - shoulders).mean()) > 12:
                gone = vanished(video, begin, t, size, home)
            shoulders = now
        still = home is not None and not gone
        seen.append((t, face, still))
    parts = stays(seen, length)
    if not any(p["home"] for p in parts):
        return []
    for before, after in zip(parts, parts[1:]):
        after["from"] = before["to"] = round(min(max(exact_moment(video, begin, after["from"], size, before["home"], after["home"]), before["from"] + 0.2), after["to"] - 0.2), 3)
    for p in parts:
        home = p["home"]
        p["mode"], p["box"] = "none", None
        if home:
            p["box"] = frame_of(home, who["around"])
            p["mode"] = "full" if home[3] > 0.3 or p["box"][2] > 0.6 else "cam"
            if marked and p["mode"] == "cam" and inside(home, marked) and 0.6 < p["box"][2] / marked[2] < 1.6:
                p["box"] = list(marked)              # still where the person marked it
        p["faces"] = [(t, f) for t, f in faces if p["from"] - 0.1 <= t < p["to"] and home and near(f, home)]
    return parts
