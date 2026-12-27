"""Checks the captions of clips that were already made, and makes the wrong ones again.

Captions are part of the picture, so a wrong clip has to be cut again from its stream. When the stream is no longer
on this computer, only the seconds that are needed are fetched again. The new clip takes the place of the old one."""
import difflib, hashlib, re, shutil, tempfile, threading, time, wave
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import core, engine, music, polite
from core import run
from downloads import Queue, explain
from engine import log, tell

RECIPES = core.DATA / "recipes"            # how each clip was made: written at every export
RESULTS = core.DATA / "recheck.json"
OLD = core.VIDEOS / "Replaced clips"     # copies that versions before 9.0 kept; the Space settings can delete them
LOCK = threading.Lock()
STYLE = ("shape", "layout", "captions", "color", "position", "hook")


def name_of(clip):
    return str(Path(clip).resolve().relative_to(core.CLIPS.resolve())).replace("\\", "/")


def recipe_file(clip):
    return RECIPES / (hashlib.md5(name_of(clip).encode()).hexdigest()[:20] + ".json")


def save_recipe(out, video, words, clip, s, facecam):
    begin, end = float(clip["start"]), float(clip["end"])
    RECIPES.mkdir(parents=True, exist_ok=True)
    core.write_json(recipe_file(out), {
        "video": str(video), "start": begin, "end": end, "title": clip.get("title", ""), "hook": clip.get("hook", ""), "type": clip.get("type", "clip"),
        "style": {k: s[k] for k in STYLE}, "facecam": facecam, "voice": clip.get("voice"),
        "words": [w for w in words if begin - 0.1 <= w["start"] < end]})


def results():
    """Results that still belong to the clip on disk; a clip exported again afterwards starts clean."""
    out = {}
    for name, r in (core.read_json(RESULTS, {}) or {}).items():
        path = core.CLIPS / name
        if path.exists() and abs(path.stat().st_mtime - r["mtime"]) < 2:
            out[str(path)] = r
    return out


def remember(clip, status, why, rules=None):
    with LOCK:
        data = core.read_json(RESULTS, {}) or {}
        data[name_of(clip)] = {"status": status, "why": why, "mtime": clip.stat().st_mtime, "rules": rules}
        core.write_json(RESULTS, data)
    log(f"{clip.stem}: {why}")


# ------------------------------------------------------------------ what is known about a clip
def projects():
    found = {}
    for file in core.PROJECTS.glob("*.json"):
        if ".speech" not in file.name and isinstance(data := core.read_json(file, None), dict) and data.get("video"):
            data["key"] = file.stem
            found.setdefault(engine.safe(Path(data["video"]).stem), []).append(data)
    return found


def info_of(clip, known, s):
    w, h, seconds = engine.probe(clip)
    if (r := core.read_json(recipe_file(clip))):
        return {**r, "exact": True, "seconds": seconds}
    m = re.search(r" (\d+)s$", clip.stem)
    begin, title = (int(m[1]) if m else 0), clip.stem[:m.start()] if m else clip.stem
    info = {"video": clip.parent.name, "start": begin, "end": begin + seconds, "title": title, "hook": title, "type": "clip",
            "facecam": None, "words": None, "exact": False, "seconds": seconds}
    shape = min(engine.SIZES, key=lambda k: abs(engine.SIZES[k][0] / engine.SIZES[k][1] - w / h))
    info["style"] = {**{k: s[k] for k in STYLE}, "shape": shape}
    made = clip.stat().st_mtime
    for p in known.get(clip.parent.name, []):
        info.update(video=p["video"], facecam=p.get("facecam") or info["facecam"])
        same = [x for x in p.get("moments", []) if int(x["start"]) == begin]
        same = [x for x in same if engine.safe(x.get("title", "")) == title] or same
        if same:
            info.update(title=same[0].get("title") or title, hook=same[0].get("hook") or same[0].get("title") or title, type=same[0].get("type", "clip"))
        # the transcript that was in use when this clip was made
        files = [f for f in core.PROJECTS.glob(p["key"] + "-*.speech*.json") if f.stat().st_mtime < made + 5]
        if files:
            file = max(files, key=lambda f: f.stat().st_mtime)
            words = (core.read_json(file, {}) or {}).get("words", [])
            if ".speech2" in file.name:
                words = engine.find_loops(words)[0]
            info["words"] = [w for w in words if begin - 0.1 <= w["start"] < info["end"]]
    return info


# ------------------------------------------------------------------ listening again
def sound(video, wav, begin=None, seconds=None):
    cut = ([] if begin is None else ["-ss", max(0, begin)])
    r = run(["ffmpeg", "-y", "-loglevel", "error", *cut, "-i", video, *([] if seconds is None else ["-t", seconds]),
             "-vn", "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", wav])
    if r.returncode or not Path(wav).exists():
        raise RuntimeError("it has no sound")


def samples(wav):
    import numpy as np
    with wave.open(str(wav)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768


def hear(wav, size, note, first_try=None):
    """Listen to one short clip by itself, so nothing said earlier in the stream can confuse it."""
    audio = samples(wav)
    talking, seconds, first = engine.speech_seconds(audio), len(audio) / 16000, None

    def main(wav, note):
        if first_try is not None:
            return first_try
        try:
            return engine.on_gpu(wav, size, note)
        except Exception as e:
            log(f"Not using the graphics card: {str(e)[:160]}")
            return engine.on_cpu(wav, size, note)
    for name, listen in [("main model", main), *engine.second_tries(size)]:
        try:
            words = listen(wav, note)
        except Exception as e:
            log(f"  {name} can't be used: {str(e)[:160]}")
            continue
        wrong = engine.problem(words, talking, seconds)
        if not wrong:
            return words, True
        log(f"  {name}: {wrong}")
        first = first if first is not None else words
    if first is None:                                # nothing could listen: never touch a clip because of that
        raise RuntimeError("speech recognition isn't working. Open Settings and press Check everything")
    return engine.find_loops(first or [])[0], False


def verdict(old, new, rules):
    """Why the captions on a clip are wrong, or "" when they are right."""
    if old is None:
        return "its old captions are unknown"
    if engine.find_loops(old)[1]:
        return "captions repeated one phrase"
    if [w["word"] for w in engine.fix_words(old, rules)] != [w["word"] for w in old]:
        return "misheard words"
    a, b = ([p for w in x if (p := engine.plain(w["word"]))] for x in (old, new))
    if (a or b) and difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() < 0.8:
        return "captions didn't match the speech"
    return ""


# ------------------------------------------------------------------ finding the stream again
def locate(clip_wav, source_wav):
    """Second in the source where the clip begins, found by its sound, and how sure that is (0-1)."""
    import numpy as np
    a, b = samples(clip_wav)[::2], samples(source_wav)[::2]
    a = a[:max(8000, len(a) - 4000)]                 # the end fades out
    if len(b) < len(a):
        b = np.pad(b, (0, len(a) - len(b)))
    n = 1 << (len(a) + len(b)).bit_length()
    match = np.fft.irfft(np.fft.rfft(b, n) * np.conj(np.fft.rfft(a, n)), n)[:len(b) - len(a) + 1]
    power = np.concatenate(([0.0], np.cumsum(b.astype(np.float64) ** 2)))
    here = np.sqrt((power[len(a):] - power[:len(power) - len(a)])[:len(match)] * float((a ** 2).sum()) + 1e-9)
    score = match / np.maximum(here, 1e-3)
    i = int(np.argmax(score))
    return i / 8000, float(score[i])


def links(video):
    m = re.search(r"\[([\w-]+)\]?[^\]]*$", Path(video).stem if Path(video).suffix.lower() in (".mp4", ".mkv", ".webm", ".mov") else str(video))
    if not m:
        return []
    if re.fullmatch(r"v\d{9,}", m[1]):
        return ["https://www.twitch.tv/videos/" + m[1][1:]]
    if re.fullmatch(r"[\w-]{11}", m[1]):
        return ["https://www.youtube.com/watch?v=" + m[1], f"https://www.instagram.com/reel/{m[1]}/"]
    return []


def fetch(url, begin, end, folder, s):
    """Download only this part of a video."""
    site = "Twitch" if "twitch" in url else "YouTube" if "youtube" in url else "Instagram"
    cmd = Queue(s, None).command({"url": url, "site": site, "section": [round(begin, 1), round(end, 1)]}, False)
    cmd[cmd.index("-o") + 1] = folder / "source.%(ext)s"
    path, error = "", ""
    proc = core.start(cmd)
    for line in proc.stdout:
        line = line.strip()
        if line.startswith("@F|"):
            path = line[3:]
        elif line.startswith("ERROR"):
            error = line
    if proc.wait() or not path or not Path(path).exists():
        low = error.lower()
        if any(w in low for w in ("does not exist", "not found", "unavailable", "404", "410")):
            raise RuntimeError("the stream is no longer online")
        raise RuntimeError(explain(error))
    return Path(path)


def source(info, clip_wav, folder, s):
    """The stream, or just the needed part of it: (file, second where the clip begins)."""
    stem, video = Path(info["video"]).stem, Path(info["video"])
    if video.is_file():
        if info["exact"]:
            return video, info["start"]
        near = max(0, info["start"] - 10)
        sound(video, folder / "near.wav", near, info["seconds"] + 20)
        at, sure = locate(clip_wav, folder / "near.wav")
        if sure > 0.5:
            return video, near + at
    part = re.search(r"\] (\d+)-(\d+)$", stem)       # the download was itself only a part of the stream
    begin = max(0, info["start"] + (int(part[1]) if part else 0) - 15)
    urls = links(info["video"])
    if not urls:
        raise RuntimeError("the stream isn't on this computer any more, and its link is unknown")
    error = None
    for url in urls:
        try:
            file = fetch(url, begin, begin + info["seconds"] + 30, folder, s)
            sound(file, folder / "far.wav")
            at, sure = locate(clip_wav, folder / "far.wav")
            if sure > 0.5:
                return file, at
            error = error or RuntimeError("couldn't find the same moment in the stream again")
            file.unlink(missing_ok=True)
        except RuntimeError as e:
            error = error or e
    raise error


def alike(a, b):
    """How much two clips look the same (0-1), to notice when an old clip used another framing."""
    import cv2, numpy as np
    scores, caps = [], [cv2.VideoCapture(str(p)) for p in (a, b)]
    for at in (4500, 6000, 7500):
        frames = []
        for cap in caps:
            cap.set(cv2.CAP_PROP_POS_MSEC, at)
            ok, f = cap.read()
            if ok:
                frames.append(cv2.resize(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), (54, 96), interpolation=cv2.INTER_AREA).astype(np.float32))
        if len(frames) == 2 and min(f.std() for f in frames) > 3:
            scores.append(float(np.corrcoef(frames[0].ravel(), frames[1].ravel())[0, 1]))
    for cap in caps:
        cap.release()
    return sorted(scores)[len(scores) // 2] if scores else 1.0


def old_facecam(clip, video, begin, shape):
    """The face cam box an old clip used, found by looking for its top part in the stream's picture."""
    import cv2, numpy as np
    W, H = engine.SIZES[shape]
    top, votes = int(H * 0.4) // 2 * 2, []
    a, b = cv2.VideoCapture(str(clip)), cv2.VideoCapture(str(video))
    for t in (4.6, 6.2, 8.1):
        a.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        b.set(cv2.CAP_PROP_POS_MSEC, (begin + t) * 1000)
        (ok1, f), (ok2, g) = a.read(), b.read()
        if not (ok1 and ok2):
            continue
        f = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)[:top]
        big = cv2.cvtColor(g, cv2.COLOR_BGR2GRAY)
        k = 960 / big.shape[1]
        big = cv2.resize(big, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
        best = (0, None)

        def attempt(width):
            nonlocal best
            w, h = int(round(width)), int(round(width * top / W))
            if w < 60 or w > big.shape[1] or h > big.shape[0]:
                return
            m = cv2.matchTemplate(big, cv2.resize(f, (w, h), interpolation=cv2.INTER_AREA), cv2.TM_CCOEFF_NORMED)
            _, score, _, (x, y) = cv2.minMaxLoc(m)
            if score > best[0]:
                best = (score, (x / big.shape[1], y / big.shape[0], w / big.shape[1], h / big.shape[0], w))
        for width in np.geomspace(70, 900, 48):
            attempt(width)
        if best[1]:
            for width in np.linspace(best[1][4] * 0.95, best[1][4] * 1.05, 24):
                attempt(width)
        votes.append(best)
    a.release(); b.release()
    good = [v for v in votes if v[0] > 0.8]
    return [round(float(x), 4) for x in max(good)[1][:4]] if len(good) >= 2 else None


# ------------------------------------------------------------------ making a clip again
def remake(clip, info, words, wav, s, encoder):
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        with engine.timed("getting the stream"):
            file, begin = source(info, wav, tmp, s)
        w, h, _ = engine.probe(file)
        style = {**s, **info["style"]}
        new = {"title": info["title"], "hook": info["hook"], "type": info["type"], "start": begin, "end": begin + info["seconds"], "voice": info.get("voice"), "mix": music.mix_of(clip)}
        moved = [{**x, "start": x["start"] + begin, "end": x["end"] + begin} for x in words]
        facecam = info["facecam"]
        if not info["exact"] and (box := old_facecam(clip, file, begin, style["shape"])):
            facecam, style["layout"] = box, "facecam"
        layouts = [style["layout"]] + ([] if info["exact"] else [l for l in ("facecam", "follow", "blur") if l != style["layout"]])
        best = None
        for layout in layouts:                       # clips from before 7.5 didn't write down their framing
            if layout == "facecam" and not facecam:
                facecam = engine.find_facecam(file)
                if not facecam and not info["exact"] and layout != style["layout"]:
                    continue
            out = tmp / f"{layout}.mp4"
            plain = not info["exact"] and s.get("track", True)      # compare the framing before anything follows the face
            engine.render(file, moved, new, out, {**style, "layout": layout, "track": style.get("track", True) and not plain}, facecam, encoder, (w, h))
            same = 1.0 if info["exact"] else alike(clip, out)
            if best is None or same > best[0]:
                best = (same, layout, out)
            if same > 0.75:
                break
        same, layout, out = best
        if same < 0.5:
            raise RuntimeError("couldn't rebuild the same framing. Export this moment again from the Clip tab")
        if not info["exact"] and s.get("track", True) and layout != "blur":
            out = tmp / "tracked.mp4"
            engine.render(file, moved, new, out, {**style, "layout": layout}, facecam, encoder, (w, h))
        try:
            core.swap(out, clip)                     # takes the place of the old version, so nothing is stored twice
        except ValueError:
            raise RuntimeError("the clip is open in another program, close it and try again") from None
        music.store(clip, new["mix"], out.with_suffix(".dry.m4a"))
        if out.with_suffix(".jpg").exists():
            shutil.copyfile(out.with_suffix(".jpg"), clip.with_suffix(".jpg"))
        if s.get("covers", True):
            try:
                import cover
                cover.after_export(clip, file, begin, begin + info["seconds"], facecam, info, log)
            except Exception as e:
                log(f"Couldn't make a thumbnail: {type(e).__name__} {str(e)[:120]}")
    # written in the stream's own times, so the next recheck finds the stream again
    if info["exact"]:
        at = info["start"]
    else:
        at = begin if Path(info["video"]).is_file() and Path(info["video"]) == file else info["start"]
    save_recipe(clip, info["video"], [{**x, "start": x["start"] + at, "end": x["end"] + at} for x in words],
                {**new, "start": at, "end": at + info["seconds"]}, {**style, "layout": layout}, facecam)
    if not info["exact"] and at == info["start"]:    # only known to the second: search for it again next time
        r = core.read_json(recipe_file(clip))
        core.write_json(recipe_file(clip), {**r, "rough": True})


def recheck(job):
    s, every = job["settings"], bool(job.get("every"))
    rules = s.get("fixes", "")
    mark = rules + " + voices" * bool(s.get("voices", True))
    clips = [Path(p) for p in job.get("paths") or []] or sorted(core.CLIPS.rglob("*.mp4"), key=lambda p: (p.parent.name, p.name))
    if not clips:
        raise SystemExit("ERROR: there are no clips to check yet.")
    known, todo, count = projects(), [], Counter()
    if not every and not job.get("paths"):           # already right, and nothing changed since
        before = {k: r for k, r in results().items() if r["status"] in ("ok", "fixed") and r.get("rules") == mark}
        skip = [c for c in clips if str(c) in before]
        clips = [c for c in clips if str(c) not in before]
        count["ok"] += len(skip)
        if skip:
            log(f"{len(skip)} clips were already checked and right, skipping them")
    with tempfile.TemporaryDirectory() as tmp:
        tmp, heard = Path(tmp), []
        wavs = [tmp / f"clip{i}.wav" for i in range(len(clips))]
        ready = {}

        def extract(i):
            try:
                sound(clips[i], wavs[i])
            except (RuntimeError, OSError):
                pass                                 # reported below, clip by clip
        if clips:
            tell(0, "Reading the sound of your clips")
            with ThreadPoolExecutor(4) as pool, engine.timed("reading sound"):
                list(pool.map(extract, range(len(clips))))
        for i, clip in enumerate(clips):
            note = f"Checking clip {i + 1} of {len(clips)}"
            tell(i / len(clips) * 50, note)
            wav = wavs[i]
            if i % 12 == 0:                          # a dozen clips per start of the speech model
                group = [k for k in range(i, min(i + 12, len(clips))) if wavs[k].exists()]
                try:
                    with engine.timed("listening"):
                        ready.update(zip(group, engine.on_gpu_many([wavs[k] for k in group], s["whisper"], note)))
                except Exception as e:
                    log(f"Listening clip by clip instead: {str(e)[:120]}")
            try:
                info = info_of(clip, known, s)
                if info.pop("rough", False):
                    info["exact"] = False
                if not wav.exists():
                    raise RuntimeError("it has no sound")
                engine.LANGUAGE.clear()
                quick = ready.get(i)
                if quick and quick[1]:
                    engine.LANGUAGE["code"] = quick[1]
                real, engine.tell = engine.tell, lambda pct, text: None      # one progress bar for all clips
                try:
                    with engine.timed("listening"):
                        words, sure = hear(wav, s["whisper"], note, quick[0] if quick else None)
                finally:
                    engine.tell = real
                heard.append([clip, info, wav, words, sure, engine.LANGUAGE.get("code", "")])
            except (RuntimeError, SystemExit, OSError) as e:
                count["failed"] += 1
                remember(clip, "failed", f"Couldn't be checked: {str(e).replace('ERROR: ', '')}")
        # shouting can be mistaken for another language: go with what the rest of the stream speaks
        usual = {}
        for clip, *_, code in heard:
            usual.setdefault(clip.parent, Counter())[code] += 1
        for item in heard:
            clip, info, wav, words, sure, code = item
            top, votes = usual[clip.parent].most_common(1)[0]
            if code and top and code != top and votes >= 3:
                log(f"{clip.stem}: heard as {code}, the rest is {top}, listening again")
                engine.LANGUAGE.clear(); engine.LANGUAGE["code"] = top
                item[3], item[4] = words, sure = hear(wav, s["whisper"], "Checking the language")
            words = item[3] = engine.fix_words(words, rules)
            why = verdict(info["words"], words, rules)
            if not why and s.get("voices", True) and "voice" not in info and info["style"].get("captions") != "none" and len(words) > 1:
                try:                                 # made before every person got their own captions
                    import voices
                    with engine.timed("telling voices apart"):
                        if any(w.get("who") for w in voices.label(clip, 0, info["seconds"], words)):
                            why = "several people shared one caption"
                except Exception as e:
                    log(f"Couldn't tell the voices apart: {type(e).__name__} {str(e)[:120]}")
            looped = why == "captions repeated one phrase"
            if not sure and not looped and not every:
                count["check"] += 1
                remember(clip, "check", "Speech is hard to make out. Watch it before posting.")
            elif why or every:
                todo.append((item, why or "made again as asked"))
            else:
                count["ok"] += 1
                remember(clip, "ok", "Captions look right", mark)
        done = 0
        if todo:
            encoder = engine.pick_encoder()
            engine.Faces()
            tell(50, f"Fixing {len(todo)} clip{'s' * (len(todo) > 1)}")

        def fix(entry):
            nonlocal done
            (clip, info, wav, words, sure, _), why = entry
            try:
                if info["words"] and engine.find_loops(info["words"])[1]:    # its title and opening text were based on invented words
                    try:
                        if not words:
                            raise ValueError("nothing is said")
                        info["title"], info["hook"] = engine.new_words(s["model"], " ".join(w["word"] for w in words))
                        info["title"], info["hook"] = polite.first(info["title"]), polite.first(info["hook"], info["title"])
                        clip.with_suffix(".txt").write_text(f"{info['title']}\n\n#{info['type']} #shorts #clips\n", encoding="utf-8")
                    except Exception as e:
                        log(f"  no new opening text: {str(e)[:120]}")
                        info["style"] = {**info["style"], "hook": False}
                remake(clip, info, words, wav, s, encoder)
                status = "fixed" if sure else "check"
                remember(clip, status, f"Fixed: {why}" if sure else f"Made again ({why}), but speech is hard to make out. Watch it before posting.", mark)
            except (Exception, SystemExit) as e:
                status = "failed"
                remember(clip, "failed", f"Not fixed ({why}): {str(e).replace('ERROR: ', '')}")
            with LOCK:
                count[status] += 1
                done += 1
                tell(50 + done / len(todo) * 50, f"Fixed {done} of {len(todo)}")
        with ThreadPoolExecutor(1 if todo and encoder == "libx264" else 2) as pool:
            list(pool.map(fix, todo))
    parts = [f"{count[k]} {text}" for k, text in (("ok", "already right"), ("fixed", "fixed"), ("check", "to check yourself"), ("failed", "not fixed")) if count[k]]
    total = sum(count.values())
    summary = f"{total} clip{'s' * (total > 1)} checked: " + ", ".join(parts) + "."
    log(summary)
    print("@" + __import__("json").dumps({"summary": summary}), flush=True)
