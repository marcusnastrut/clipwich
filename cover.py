"""Thumbnails that stand out: the streamer cut out of the picture, big, in front of the game or a bright color, with a few large words.

When a clip is made, its best pictures are kept without captions, so a thumbnail can be changed later without the stream.
Nothing about the person is changed except light and color."""
import math, re, shutil, tempfile, threading
from pathlib import Path
import core, music
from core import run

FOLDER, FONT = core.DATA / "covers", core.HERE / "thumbnail.ttf"
CUT = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2net_human_seg.onnx"      # U-2-Net, Apache 2.0
COLORS = {"yellow": (255, 206, 30), "red": (255, 74, 58), "green": (76, 217, 84), "blue": (52, 168, 255), "purple": (176, 98, 255), "orange": (255, 138, 30)}
LOOKS = ("game", "color", "close")
KEEP, W, H = 6, 1080, 1920
LOCK, MODEL = threading.RLock(), {}


def folder_of(clip):
    return FOLDER / music.id_of(clip)


def image_of(clip):
    """The finished thumbnail lies next to the clip, ready to be dragged onto the upload page."""
    return Path(clip).with_name(Path(clip).stem + " thumbnail.jpg")


# ------------------------------------------------------------------ choosing pictures
def collect(video, begin, end, facecam=None, clean=True):
    """The best moments for a thumbnail: a big sharp face while it is loud. Returns [{t, face, cam, clean}] and the frames."""
    import cv2, numpy as np
    from engine import Faces
    from recheck import samples, sound
    found, length = [], max(end - begin, 1)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        step = max(length / 45, 0.7)
        run(["ffmpeg", "-y", "-loglevel", "error", "-ss", begin, "-i", video, "-t", length, "-vf", f"fps=1/{step},scale=960:-2", "-q:v", "3", tmp / "%03d.jpg"])
        level = np.zeros(1)
        try:
            sound(video, tmp / "a.wav", begin, length)
            audio = samples(tmp / "a.wav")
            level = np.sqrt((audio[:len(audio) // 1600 * 1600].reshape(-1, 1600) ** 2).mean(1)) if len(audio) > 1600 else level
        except Exception:
            pass                                         # no sound: only the picture counts
        level, faces = level / max(float(level.max()), 1e-6), Faces()
        for n, file in enumerate(sorted(tmp.glob("*.jpg"))):
            frame = cv2.imread(str(file))
            if frame is None:
                continue
            t = min((n + 0.5) * step, length - 0.1)
            boxes = [f for f in faces(frame) if not facecam or inside(f, facecam)]
            face = max(boxes, key=lambda f: f[2] * f[3], default=None)
            area = frame
            if face or facecam:
                x, y, w, h = face or facecam
                area = frame[int(max(y, 0) * frame.shape[0]):int((y + h) * frame.shape[0]) + 1, int(max(x, 0) * frame.shape[1]):int((x + w) * frame.shape[1]) + 1]
            sharp = min(math.log10(cv2.Laplacian(cv2.cvtColor(area, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var() + 1) / 3, 1) if area.size else 0
            loud = float(level[int(t * 10):int(t * 10) + 5].mean()) if len(level) > int(t * 10) else 0
            found.append({"t": round(t, 2), "face": [round(float(v), 4) for v in face] if face else None, "score": bool(face) + loud + 0.6 * sharp})
        best = []
        for f in sorted(found, key=lambda f: -f["score"]):
            if all(abs(f["t"] - b["t"]) >= min(2, length / 10) for b in best):
                best.append(f)
            if len(best) == KEEP:
                break
        frames = []
        for f in best:
            out = tmp / "big.png"
            out.unlink(missing_ok=True)
            run(["ffmpeg", "-y", "-loglevel", "error", "-ss", begin + f["t"], "-i", video, "-frames:v", "1", out])
            frames.append(cv2.imread(str(out)))
    pairs = [({"t": f["t"], "face": f["face"], "cam": facecam, "clean": clean}, p) for f, p in zip(best, frames) if p is not None]
    return pairs


def inside(f, cam):
    x, y = f[0] + f[2] / 2, f[1] + f[3] / 2
    return cam[0] <= x <= cam[0] + cam[2] and cam[1] <= y <= cam[1] + cam[3]


def write(path, picture, quality=93):
    import cv2
    ok, data = cv2.imencode(path.suffix, picture, [cv2.IMWRITE_JPEG_QUALITY, quality] if path.suffix == ".jpg" else [])
    path.write_bytes(data.tobytes())                      # imwrite can't handle every letter in a Windows path


def read(path, flag=1):
    import cv2, numpy as np
    return cv2.imdecode(np.frombuffer(Path(path).read_bytes(), np.uint8), flag)


def keep_stills(clip, pairs):
    home = folder_of(clip)
    old = core.read_json(home / "note.json", {}) or {}
    shutil.rmtree(home, ignore_errors=True)
    home.mkdir(parents=True, exist_ok=True)
    for n, (_, picture) in enumerate(pairs):
        write(home / f"{n}.jpg", picture)
    note = {"stills": [s for s, _ in pairs], "choice": {k: v for k, v in (old.get("choice") or {}).items() if k != "still"}}
    core.write_json(home / "note.json", note)
    return note


def after_export(clip, video, begin, end, facecam, info, log=print):
    """Called when a clip was made (again): new pictures, and a first thumbnail. Texts and colors that were chosen before stay."""
    note = keep_stills(clip, collect(video, begin, end, facecam))
    if note["stills"]:
        save(clip, {**suggested(info), **note["choice"]})
        log("Thumbnail made")


def suggested(info):
    kind = info.get("type", "")
    return {"look": "game", "color": {"angry": "red", "emotional": "blue", "funny": "yellow"}.get(kind, "yellow"), "still": 0, "text": short(info.get("hook") or info.get("title") or "")}


def short(text):
    """At most 5 words, because a thumbnail is seen as small as a stamp."""
    import polite
    words = re.sub(r"\s+", " ", polite.tame(text)).strip(" .,!-").split()
    small = {"the", "a", "an", "and", "or", "of", "to", "in", "on", "at", "for", "with", "about", "but", "his", "her", "my", "that"}
    words = words[:5]
    while len(words) > 2 and words[-1].lower() in small:
        words.pop()
    return " ".join(words)


# ------------------------------------------------------------------ cutting out the streamer
def cutter():
    with LOCK:
        if "cut" not in MODEL:
            import onnxruntime as ort
            from engine import fetch
            path = core.DATA / "cutout.onnx"
            if not path.exists():
                fetch(CUT, path, "Fetching the thumbnail model (once, 176 MB)")
            options = ort.SessionOptions()
            options.intra_op_num_threads, options.log_severity_level = 4, 3
            try:
                MODEL["cut"] = ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])
            except Exception:
                path.unlink(missing_ok=True)              # damaged: fetch it again next time
                raise
        return MODEL["cut"]


def person_box(still, shape):
    """The part of the picture with the streamer: around the face, but never outside the face cam."""
    ph, pw = shape[:2]
    if still.get("guess"):
        return still["guess"]
    cam = still.get("cam") or [0, 0, 1, 1]
    left, top, right, bottom = cam[0] * pw, cam[1] * ph, (cam[0] + cam[2]) * pw, (cam[1] + cam[3]) * ph
    if still.get("face"):
        x, y, w, h = still["face"][0] * pw, still["face"][1] * ph, still["face"][2] * pw, still["face"][3] * ph
        left, right = max(left, x + w / 2 - 1.9 * w), min(right, x + w / 2 + 1.9 * w)
        top, bottom = max(top, y - 0.9 * h), min(bottom, y + 2.3 * h)
    return [int(v) for v in (left, top, right, bottom)]


def cutout(clip, n, still):
    """The streamer without background, as a picture with transparency. None if there is nobody that can be cut out."""
    import cv2, numpy as np
    kept, none = folder_of(clip) / f"{n}-cut.png", folder_of(clip) / f"{n}-none"
    if kept.exists():
        return read(kept, cv2.IMREAD_UNCHANGED)
    if none.exists() or not (still.get("face") or still.get("cam")):
        return None
    picture = read(folder_of(clip) / f"{n}.jpg")
    a, b, c, d = person_box(still, picture.shape)
    area = picture[b:d, a:c]
    if min(area.shape[:2]) < 40:
        return None
    x = cv2.cvtColor(cv2.resize(area, (320, 320), interpolation=cv2.INTER_AREA if area.shape[1] > 320 else cv2.INTER_CUBIC), cv2.COLOR_BGR2RGB).astype(np.float32)
    x = ((x / max(float(x.max()), 1) - [0.485, 0.456, 0.406]) / [0.229, 0.224, 0.225]).transpose(2, 0, 1)[None].astype(np.float32)
    model = cutter()
    mask = model.run(None, {model.get_inputs()[0].name: x})[0][0, 0]
    mask = (mask - mask.min()) / max(float(mask.max() - mask.min()), 1e-6)
    mask = np.clip((cv2.resize(mask, (area.shape[1], area.shape[0]), interpolation=cv2.INTER_CUBIC) - 0.25) / 0.5, 0, 1)
    count, parts, sizes, _ = cv2.connectedComponentsWithStats((mask > 0.5).astype(np.uint8))
    sure = count > 1 and 0.08 < mask.mean() < 0.93
    if sure and still.get("face"):
        fx, fy, fw, fh = still["face"]
        face = mask[max(int(fy * picture.shape[0]) - b, 0):int((fy + fh) * picture.shape[0]) - b, max(int(fx * picture.shape[1]) - a, 0):int((fx + fw) * picture.shape[1]) - a]
        sure = face.size and face.mean() > 0.75
    elif sure:                                            # an avatar, or a face that wasn't recognised: one clear shape that stands at the bottom
        shape = parts == 1 + int(np.argmax(sizes[1:, cv2.CC_STAT_AREA]))
        sure = shape[-max(shape.shape[0] // 25, 1):].any() and shape.sum() > 0.85 * (mask > 0.5).sum() and ((mask > 0.1) & (mask < 0.9)).mean() < 0.12
    if not sure:
        none.touch()                                      # a mask, a cartoon or a bad picture: the cam is used as it is
        return None
    main = 1 + int(np.argmax(sizes[1:, cv2.CC_STAT_AREA]))
    near = cv2.dilate((parts == main).astype(np.uint8), np.ones((9, 9)))
    result = np.dstack([area, (mask * near * 255).astype(np.uint8)])
    if not still.get("face"):                             # where the head must be, to place it
        rows = np.flatnonzero((result[..., 3] > 128).any(1))
        top, tall = rows[0], (rows[-1] - rows[0]) * 0.42
        cols = np.flatnonzero((result[int(top):int(top + tall), :, 3] > 128).any(0))
        wide = (cols[-1] - cols[0]) * 0.65
        still["face"] = [round(float(v), 4) for v in ((a + (cols[0] + cols[-1] - wide) / 2) / picture.shape[1], (b + top + tall * 0.25) / picture.shape[0], wide / picture.shape[1], tall * 0.75 / picture.shape[0])]
        still["guess"] = [a, b, c, d]
        note = core.read_json(folder_of(clip) / "note.json", {})
        note["stills"][n] = still
        core.write_json(folder_of(clip) / "note.json", note)
    write(kept, result)
    return result


# ------------------------------------------------------------------ putting it together
def lively(picture, color=1.25, contrast=1.08):
    import cv2, numpy as np
    hsv = cv2.cvtColor(picture, cv2.COLOR_BGR2HSV).astype(np.float32)
    hsv[..., 1] = np.clip(hsv[..., 1] * color, 0, 255)
    out = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR).astype(np.float32)
    return np.clip((out - 128) * contrast + 134, 0, 255).astype(np.uint8)


def fill(picture, w, h, middle=0.5):
    """Fill a frame, cut at the sides or at top and bottom."""
    import cv2
    ph, pw = picture.shape[:2]
    s = max(w / pw, h / ph)
    big = cv2.resize(picture, (max(math.ceil(pw * s), w), max(math.ceil(ph * s), h)), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
    x = int(min(max(middle * big.shape[1] - w / 2, 0), big.shape[1] - w))
    y = (big.shape[0] - h) // 2
    return big[y:y + h, x:x + w].copy()


def rays(w, h, color, at):
    import cv2, numpy as np
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    turn, far = np.arctan2(yy - at[1], xx - at[0]), np.hypot(xx - at[0], yy - at[1]) / h
    stripe = np.clip(np.sin(turn * 11) * w / 40 * np.maximum(far, 0.05) * 3 + 0.5, 0, 1)[..., None]
    base = np.array(color[::-1], np.float32)
    out = base * (1 - stripe * 0.2) + np.clip(0.55 - far, 0, 1)[..., None] * 150
    return np.clip(out * (1 - np.clip(far - 0.45, 0, 1)[..., None] * 0.7), 0, 255).astype(np.uint8)


def paste(back, front, x, y, k):
    """Put a cut-out in front, with a white edge and a soft shadow."""
    import cv2, numpy as np
    h, w = back.shape[:2]
    alpha = np.zeros((h, w), np.uint8)
    layer = np.zeros((h, w, 3), np.uint8)
    x0, y0, x1, y1 = max(x, 0), max(y, 0), min(x + front.shape[1], w), min(y + front.shape[0], h)
    if x1 <= x0 or y1 <= y0:
        return back
    part = front[y0 - y:y1 - y, x0 - x:x1 - x]
    alpha[y0:y1, x0:x1], layer[y0:y1, x0:x1] = part[..., 3], part[..., :3]
    ring = 2 * int(11 * k) + 1
    edge = cv2.GaussianBlur(cv2.dilate(alpha, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (ring, ring))), (0, 0), max(1.2 * k, 0.6))
    small = cv2.resize(edge, (w // 8, h // 8), interpolation=cv2.INTER_AREA)
    shadow = cv2.resize(cv2.GaussianBlur(small, (0, 0), max(4 * k, 1)), (w, h))
    out = back.astype(np.float32) * (1 - shadow[..., None] / 255 * 0.6)
    e, a = edge[..., None] / 255, alpha[..., None] / 255
    out = out * (1 - e) + 255 * e
    return np.clip(out * (1 - a) + layer * a, 0, 255).astype(np.uint8)


def sharpen(picture, k):
    import cv2
    soft = cv2.GaussianBlur(picture, (0, 0), 3 * k)
    return cv2.addWeighted(picture, 1.5, soft, -0.5, 0)


def background(picture, still, w, h, k):
    """The game next to the face cam, brought alive and a bit out of focus so the person stands out."""
    import cv2, numpy as np
    cam, middle = still.get("cam"), 0.5
    if not still.get("clean", True):                      # captions are in this picture, so blur it until they're gone
        return cv2.resize(cv2.GaussianBlur(cv2.resize(fill(lively(picture, 1.5), 270, 480), (54, 96)), (0, 0), 3), (w, h), interpolation=cv2.INTER_CUBIC)
    if cam and cam[2] < 0.7:
        middle = 0.62 if cam[0] + cam[2] / 2 < 0.5 else 0.38
    if cam and cam[2] >= 0.7 and cam[1] < 0.1 and cam[3] < 0.6:      # the cam fills the top: only the game below it
        picture = picture[int((cam[1] + cam[3]) * picture.shape[0]):]
    out = cv2.GaussianBlur(lively(fill(picture, w, h, middle), 1.55, 1.15), (0, 0), 5 * k)
    dark = np.linspace(0.62, 1, h, dtype=np.float32)[:, None, None]      # calmer behind the words
    return (out * dark).astype(np.uint8)


def words_on(picture, text, color, k, box):
    """Few, large words with a thick edge. The strongest word gets the color; *stars* choose another one."""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont, ImageFilter
    raw = text.split()[:8]
    marked = [i for i, t in enumerate(raw) if len(t) > 2 and t.startswith("*") and t.rstrip("!?.,").endswith("*")]
    plain = [t.replace("*", "").upper() for t in raw]
    plain = [re.sub(r"[^\w\s!?.,'’$%&+:-]", "", t) for t in plain]
    keep = [i for i, t in enumerate(plain) if t]
    if not keep:
        return picture
    strong = set(marked) or {next((i for i in keep if len(raw[i]) > 1 and raw[i].strip("!?.,").isupper() and raw[i].isalpha()), max(keep, key=lambda i: len(plain[i])))}
    x0, y0, x1, y1 = box
    wide, tall, best = x1 - x0, y1 - y0, None
    probe = ImageDraw.Draw(Image.new("L", (8, 8)))
    for lines in range(1, min(3, len(keep)) + 1):          # the split that allows the largest letters
        for cuts in splits(len(keep), lines):
            rows = [[keep[i] for i in range(a, b)] for a, b in cuts]
            unit = ImageFont.truetype(str(FONT), 200)
            most = max(probe.textlength(" ".join(plain[i] for i in r), font=unit) for r in rows)
            size = min(200 * wide / most, tall / (lines * 1.17), 330 * k)
            if best is None or size > best[0] * 1.02:
                best = (size, rows)
    size, rows = int(best[0]), best[1]
    font, stroke = ImageFont.truetype(str(FONT), size), max(int(size * 0.075), 2)
    layer = Image.new("RGBA", (picture.shape[1], picture.shape[0]), (0, 0, 0, 0))
    draw, step = ImageDraw.Draw(layer), size * 1.17
    y = y0 + (tall - step * len(rows)) / 2
    for r in rows:
        x = x0 + (wide - probe.textlength(" ".join(plain[i] for i in r), font=font)) / 2
        for i in r:
            draw.text((x, y - size * 0.18), plain[i], font=font, fill=COLORS[color] if i in strong else (255, 255, 255), stroke_width=stroke, stroke_fill=(12, 12, 12))
            x += probe.textlength(plain[i] + " ", font=font)
        y += step
    layer = layer.rotate(2.5, Image.BICUBIC, center=((x0 + x1) / 2, (y0 + y1) / 2))
    shade = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    shade.paste((0, 0, 0, 190), (0, int(9 * k)), layer.getchannel("A"))
    base = Image.fromarray(picture[..., ::-1]).convert("RGBA")
    base.alpha_composite(shade.filter(ImageFilter.GaussianBlur(7 * k)))
    base.alpha_composite(layer)
    return np.array(base.convert("RGB"))[..., ::-1].copy()


def splits(n, lines):
    if lines == 1:
        return [[(0, n)]]
    if lines == 2:
        return [[(0, a), (a, n)] for a in range(1, n)]
    return [[(0, a), (a, b), (b, n)] for a in range(1, n - 1) for b in range(a + 1, n)]


def draw(clip, choice, k):
    """One thumbnail; k = 1 is 1080 x 1920."""
    import cv2, numpy as np
    note = core.read_json(folder_of(clip) / "note.json", {}) or {}
    stills = note.get("stills") or []
    if not stills:
        raise ValueError("There is no picture for a thumbnail yet.")
    n = choice["still"] if choice["still"] < len(stills) else 0
    still, picture = stills[n], read(folder_of(clip) / f"{n}.jpg")
    w, h, color = int(W * k), int(H * k), COLORS[choice["color"]]
    text_box = [int(70 * k), int(255 * k), int(1010 * k), int(715 * k)]          # inside what TikTok shows on a profile
    if choice["look"] == "close" or not (still.get("face") or still.get("cam")):
        a, b, c, d = person_box(still, picture.shape) if still.get("face") or still.get("cam") else (0, 0, picture.shape[1], picture.shape[0])
        out = lively(fill(picture[b:d, a:c], w, h, face_middle(still, picture.shape, a, c)), 1.2, 1.12)
        out = sharpen(out, k)
        shade = np.clip((np.arange(h) / h - 0.45) * 2.2, 0, 0.75)[:, None, None]
        out = (out * (1 - shade)).astype(np.uint8)
        edge = int(20 * k)
        cv2.rectangle(out, (edge // 2, edge // 2), (w - edge // 2, h - edge // 2), color[::-1], edge)
        return words_on(out, choice["text"], choice["color"], k, [text_box[0], int(1130 * k), text_box[2], int(1590 * k)])
    person = None
    with LOCK:
        try:
            person = cutout(clip, n, still)
        except Exception as e:                             # no internet for the model yet: the cam in a frame still works
            print(f"Couldn't cut out the streamer: {type(e).__name__} {str(e)[:120]}", flush=True)
    has_text = bool(choice["text"].strip())
    out = background(picture, still, w, h, k) if choice["look"] == "game" else rays(w, h, color, (w / 2, h * 0.6))
    if person is not None:
        fw = still["face"][2] * picture.shape[1]
        s = max(470 * k / fw, w * 1.02 / person.shape[1])      # a big face, and shoulders that reach both sides
        s = min(s, 1.7 * 470 * k / fw)
        big = cv2.resize(person, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC if s > 1 else cv2.INTER_AREA)
        big = np.dstack([sharpen(lively(big[..., :3], 1.18), k), big[..., 3]])
        a, b, _, _ = person_box(still, picture.shape)
        middle = ((still["face"][0] + still["face"][2] / 2) * picture.shape[1] - a) * s
        x = int(w / 2 - middle)
        x = max(min(x, 0), w - big.shape[1]) if big.shape[1] >= w else (w - big.shape[1]) // 2
        head = np.argmax((big[..., 3] > 128).any(1))
        y = h - big.shape[0]
        beheaded = (big[int(head) + 2, :, 3] > 128).mean() > 0.12      # the cam ends in the middle of the head: hide that edge behind the words
        room = int(((610 if beheaded else 720) if has_text else 300) * k)
        if y + head > room + (0 if beheaded else 260 * k):     # too low: a larger person instead of an empty middle
            grow = min((h - room) / max(big.shape[0] - head, 1), 1.6 if beheaded else 1.45)
            big = cv2.resize(big, None, fx=grow, fy=grow, interpolation=cv2.INTER_CUBIC)
            x, y = int(w / 2 - middle * grow), h - big.shape[0]
            x = max(min(x, 0), w - big.shape[1]) if big.shape[1] >= w else (w - big.shape[1]) // 2
        out = paste(out, big, x, y, k)
    elif still.get("face") or still.get("cam"):            # the cam as a picture in a thick frame
        a, b, c, d = person_box(still, picture.shape)
        cw, ch = int(900 * k), int(900 * k)
        card = cv2.copyMakeBorder(sharpen(lively(fill(picture[b:d, a:c], cw, ch, face_middle(still, picture.shape, a, c))), k), *[int(16 * k)] * 4, cv2.BORDER_CONSTANT, value=(255, 255, 255))
        card = np.dstack([card, np.full(card.shape[:2], 255, np.uint8)])
        turn = cv2.getRotationMatrix2D((card.shape[1] / 2, card.shape[0] / 2), 3, 1)
        pad = int(40 * k)
        card = cv2.copyMakeBorder(card, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=(0, 0, 0, 0))
        turn[:, 2] += pad
        out = paste(out, cv2.warpAffine(card, turn, (card.shape[1], card.shape[0]), flags=cv2.INTER_LINEAR), (w - card.shape[1]) // 2, int((760 if has_text else 480) * k) - pad, k)
    return words_on(out, choice["text"], choice["color"], k, text_box)


def face_middle(still, shape, a, c):
    return ((still["face"][0] + still["face"][2] / 2) * shape[1] - a) / max(c - a, 1) if still.get("face") else 0.5


# ------------------------------------------------------------------ for the window
def clean_choice(choice):
    choice = choice if isinstance(choice, dict) else {}
    still = choice.get("still", 0)
    return {"look": choice.get("look") if choice.get("look") in LOOKS else "game", "color": choice.get("color") if choice.get("color") in COLORS else "yellow",
            "still": still if isinstance(still, int) and 0 <= still < KEEP else 0, "text": str(choice.get("text", ""))[:60]}


def details(clip):
    """What the thumbnail window shows. Clips from before 9.1 get their pictures now, from the stream if it's still here."""
    import post, recheck
    clip = Path(clip)
    info = core.read_json(recheck.recipe_file(clip), {}) or {}
    with LOCK:
        note = core.read_json(folder_of(clip) / "note.json", {}) or {}
        if not note.get("stills"):
            video = Path(info.get("video") or "-")
            if video.is_file():
                pairs = collect(video, info["start"], info["end"], info.get("facecam"))
            else:
                import engine
                pairs = collect(clip, 0, engine.probe(clip)[2], None, clean=False)
            note = keep_stills(clip, pairs)
    if not note["stills"]:
        raise ValueError("No picture could be read from this clip.")
    if not info:
        info = {"title": re.sub(r" \d+s$", "", clip.stem)}
    ideas = core.read_json(post.file_of(clip, "ideas"), {}) or {}
    texts = list(dict.fromkeys(filter(None, [*map(short, ideas.get("covers", [])), short(info.get("hook", "")), short(info.get("title", ""))])))
    done = image_of(clip)
    return {"stills": [str(folder_of(clip) / f"{n}.jpg") for n in range(len(note["stills"]))], "choice": clean_choice({**suggested(info), **note.get("choice", {})}),
            "texts": texts[:5], "colors": {k: "#%02x%02x%02x" % v for k, v in COLORS.items()}, "done": str(done) if done.exists() else "", "clean": note["stills"][0].get("clean", True)}


def preview(clip, choice):
    choice = clean_choice(choice)
    path = folder_of(clip) / f"preview-{choice['look']}.jpg"
    write(path, draw(clip, choice, 0.5), 88)
    return str(path)


def save(clip, choice):
    """The final picture, in the size that YouTube recommends."""
    choice = clean_choice(choice)
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "cover.jpg"
        write(out, draw(clip, choice, 2), 90)
        core.swap(out, image_of(clip))
    note = core.read_json(folder_of(clip) / "note.json", {}) or {}
    core.write_json(folder_of(clip) / "note.json", {**note, "choice": choice})
    return str(image_of(clip))


def forget(clip):
    shutil.rmtree(folder_of(clip), ignore_errors=True)
    image_of(clip).unlink(missing_ok=True)
