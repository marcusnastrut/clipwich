"""Who says what. Two small models listen to a clip: one marks when somebody talks, also when people talk at the same
time, the other recognises whose voice it is. Every caption word then gets a person, so voices never share a caption."""
import tarfile, tempfile, threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import core
from core import run
from engine import fetch, log

HOME = "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
TURNS = HOME + "speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2"      # pyannote, MIT licence
VOICE = HOME + "speaker-recongition-models/3dspeaker_speech_campplus_sv_en_voxceleb_16k.onnx"  # 3D-Speaker, Apache 2.0
RATE, WINDOW, STEP, HOP = 16000, 160000, 40000, 270       # the first model hears 10 seconds at a time
CLASSES = ((0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 0), (1, 0, 1), (0, 1, 1))
SAME, SURELY_SAME = 0.36, 0.60                            # how alike two pieces must sound to be one person
TIE, DASH, END, COMMA, MIDDLE = 0.02, 0.7, 0.25, 0.35, 0.7         # what it takes to change person, see assign()
LOCK, MODELS = threading.Lock(), {}


def models():
    """Fetched once (35 MB), and shared by clips that are made at the same time."""
    with LOCK:
        if not MODELS:
            import onnxruntime as ort
            turns, voice = core.DATA / "turns.onnx", core.DATA / "voice.onnx"
            if not turns.exists():
                packed = core.DATA / "turns.tar.bz2"
                fetch(TURNS, packed, "Fetching the voice model")
                with tarfile.open(packed) as t:
                    data = t.extractfile(next(m for m in t.getmembers() if m.name.endswith("/model.onnx"))).read()
                part = core.DATA / "turns.part"
                part.write_bytes(data)
                part.replace(turns)
                packed.unlink()
            if not voice.exists():
                fetch(VOICE, voice, "Fetching the voice model")
            options = ort.SessionOptions()
            options.intra_op_num_threads, options.log_severity_level = 4, 3
            for name, path in (("turns", turns), ("voice", voice)):
                try:
                    MODELS[name] = ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])
                except Exception:
                    MODELS.clear()
                    path.unlink(missing_ok=True)          # damaged: fetch it again next time
                    raise
    return MODELS


def spectrum(audio):
    """The 80 mel bands that the voice model was trained on."""
    import numpy as np
    n, hop, size = 400, 160, 512
    frames = np.lib.stride_tricks.sliding_window_view(audio, n)[::hop] * 32768.0
    frames = frames - frames.mean(1, keepdims=True)
    frames = np.concatenate([frames[:, :1] * 0.03, frames[:, 1:] - 0.97 * frames[:, :-1]], 1)
    window = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(n) / (n - 1))) ** 0.85
    power = np.abs(np.fft.rfft(frames * window, size)) ** 2
    mel = lambda f: 1127 * np.log(1 + f / 700)
    edges = np.linspace(mel(20), mel(8000), 82)
    at = mel(np.arange(size // 2 + 1) * RATE / size)
    left, middle, right = edges[:-2, None], edges[1:-1, None], edges[2:, None]
    bank = np.maximum(0, np.minimum((at - left) / (middle - left), (right - at) / (right - middle)))
    out = np.log(np.maximum(power @ bank.T, 1.2e-7))
    return (out - out.mean(0)).astype(np.float32)


def sound_of(group):
    """The average voice of one person's pieces."""
    import numpy as np
    heard = [p["voice"] * min(p["alone"], 4) for p in group if "voice" in p]
    return sum(heard) / np.linalg.norm(sum(heard)) if heard else np.zeros(512)


def people(audio):
    """How much each person talks at every moment: an array [moments, people], one moment every 270 samples."""
    import numpy as np
    m, total = models(), len(audio)
    starts = list(range(0, max(total - WINDOW, 0) + STEP, STEP))
    padded = np.pad(audio, (0, starts[-1] + WINDOW - total))
    pieces, length = [], 0
    for n, start in enumerate(starts):
        part = padded[start:start + WINDOW].astype(np.float32)
        scores = m["turns"].run(None, {"x": part[None, None]})[0][0]
        talk = (np.exp(scores) @ np.array(CLASSES, np.float32))
        length = len(talk)
        busy = talk > 0.5
        for who in range(3):
            alone = busy[:, who] & (busy.sum(1) == 1)
            if busy[:, who].sum() * HOP < 0.25 * RATE:
                continue
            mark = np.repeat(alone, HOP)
            mark = np.pad(mark, (495 - HOP // 2, WINDOW))[:WINDOW]
            pieces.append({"window": n, "at": round(start / HOP), "talk": talk[:, who], "alone": alone.sum() * HOP / RATE, "sound": part[mark]})
    known = [p for p in pieces if p["alone"] >= 0.6]
    for p in known:
        v = m["voice"].run(None, {"x": spectrum(p["sound"])[None]})[0][0]
        p["voice"] = v / np.linalg.norm(v)
    # put the pieces of one person together, the most alike first
    groups = [[p] for p in known]
    while len(groups) > 1:
        best = None
        for i in range(len(groups)):
            for j in range(i):
                a, b = groups[i], groups[j]
                like = float(sound_of(a) @ sound_of(b))
                apart = {p["window"] for p in a} & {p["window"] for p in b}      # heard side by side as two people
                if like > (SURELY_SAME if apart else SAME) and (best is None or like > best[0]):
                    best = (like, i, j)
        if not best:
            break
        groups[best[2]] += groups.pop(best[1])
    # somebody who only talks through others is never heard alone, so the voice can't be recognised. Their own times
    # still tell them apart: they are somebody else than the people heard next to them.
    hidden = []
    for p in pieces:
        if "voice" in p or (p["talk"] > 0.5).sum() * HOP < RATE:
            continue
        fits = []
        for g in groups:
            if any(q["window"] == p["window"] for q in g):
                continue
            near = [q for q in g if abs(q["window"] - p["window"]) <= 2]
            for q in near:                           # the same moments, seen from a neighbouring window
                shift = q["at"] - p["at"]
                x, y = (p["talk"][shift:], q["talk"][:length - shift]) if shift >= 0 else (p["talk"][:shift], q["talk"][-shift:])
                either = np.maximum(x, y).sum()
                fits.append((np.minimum(x, y).sum() / either if either > 30 else 0, id(g)))
        good = max(fits, default=(0, 0))
        next((g for g in groups if id(g) == good[1]), hidden).append(p) if good[0] > 0.6 else hidden.append(p)
    if hidden:
        groups.append(hidden)
    size = round(starts[-1] / HOP) + length + 1
    table, seen = np.zeros((size, len(groups))), np.zeros(size)
    for n, start in enumerate(starts):
        at = round(start / HOP)
        seen[at:at + length] += 1
    for g, group in enumerate(groups):
        for n in {p["window"] for p in group}:
            same = [p for p in group if p["window"] == n]
            table[same[0]["at"]:same[0]["at"] + length, g] += np.max([p["talk"] for p in same], 0)
    table /= np.maximum(seen, 1)[:, None]
    return table, groups


def assign(words, table, offset):
    """Give each word the person who talks during it. Changing person costs something, less after a pause or a full stop,
    because word times are never exact."""
    import numpy as np
    count = table.shape[1]
    said, dash = [], [w["word"].startswith(("-", "\u2013")) for w in words]
    most = TIE * (np.arange(count) == (table > 0.5).sum(0).argmax())      # who gets a word when two people talk equally
    for w in words:
        a, b = ((w[k] - offset) * RATE / HOP for k in ("start", "end"))
        a, b = int(max(a, 0)), int(max(b, a + 6))
        part = table[a:b + 1]
        # everybody who clearly talks counts the same, or the loudest would get all the words
        said.append(np.clip((part.mean(0) - 0.15) / 0.3, 0, 1) if len(part) else np.zeros(count))
        said[-1] = said[-1] + most
    score, back = np.array(said[0]), []
    for i in range(1, len(words)):
        gap = words[i]["start"] - words[i - 1]["end"]
        cost = -DASH if dash[i] else END if gap > 0.5 or words[i - 1]["word"].endswith((".", "!", "?")) else COMMA if words[i - 1]["word"].endswith(",") else MIDDLE
        # speech recognition writes a dash where somebody else takes over
        rest = np.array([[score[q] - cost if q != p else score[p] for q in range(count)] for p in range(count)])
        back.append(rest.argmax(1))
        score = rest.max(1) + said[i]
    who = [int(score.argmax())]
    for b in reversed(back):
        who.append(int(b[who[-1]]))
    return who[::-1]


def host(video, words):
    """The voice of the streamer: whoever talks most in pieces from all over the video. Remembered for next time."""
    import numpy as np
    from recheck import samples, sound
    file = core.PROJECTS / f"{core.key_of(video)}.voice.json"
    if (saved := core.read_json(file)):
        return saved
    times = [w["start"] for w in words]
    if len(times) < 20:
        return None
    spots = sorted({int(times[int(i)] // 10) * 10 for i in np.linspace(0, len(times) - 1, 18)})
    with tempfile.TemporaryDirectory() as tmp:
        def piece(at):
            wav = Path(tmp) / f"{at}.wav"
            sound(video, wav, at, 10)
            return samples(wav)
        with ThreadPoolExecutor(4) as pool:
            audio = np.concatenate(list(pool.map(piece, spots)))
    table, groups = people(audio)
    if not groups:
        return None
    voice = [round(float(x), 4) for x in sound_of(groups[int((table > 0.5).sum(0).argmax())])]
    core.write_json(file, voice)
    return voice


def label(video, begin, end, words, streamer=None):
    """The words of a clip, each with "who": 0 for the streamer (or else whoever talks most), then 1, 2..."""
    mine = [w for w in words if begin - 0.1 <= w["start"] < end]
    if len(mine) < 2:
        return words
    import numpy as np
    from recheck import samples, sound
    start = max(0.0, begin - 5)
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "voices.wav"
        sound(video, wav, start, end + 5 - start)
        audio = samples(wav)
    table, groups = people(audio)
    if len(groups) < 2:
        return words
    who = assign(mine, table, start)
    order = sorted(set(who), key=lambda p: -who.count(p))
    if streamer:
        like = {p: float(np.dot(sound_of(groups[p]), streamer)) for p in order}
        if max(like.values()) > SAME:
            order.sort(key=lambda p: p != max(like, key=like.get))
    if len(order) < 2:
        return words
    log(f"{len(order)} people talk in this clip, so each gets their own captions")
    return [{**w, "who": order.index(p)} for w, p in zip(mine, who)]
