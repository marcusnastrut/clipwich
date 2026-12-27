"""The clipping work. Runs as its own process: python engine.py job.json
Lines starting with @ are progress messages for the window; everything else is log text."""
import json, os, re, shutil, subprocess, sys, tempfile, threading, time, urllib.error, urllib.request, wave, zipfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
import core, groq, music, polite
from core import run

os.environ.setdefault("OPENCV_LOG_LEVEL", "SILENT")
os.environ.setdefault("OPENCV_FFMPEG_LOGLEVEL", "-8")   # no decoder chatter from face tracking
OLLAMA = os.getenv("CLIPPER_OLLAMA", "http://127.0.0.1:11434")
WHISPER_ZIP = "https://github.com/jerryshell/whisper.cpp-windows-vulkan-bin/releases/download/v1.0.0/whisper.cpp-windows-vulkan.zip"
GGML = {"small": "ggml-small-q5_1.bin", "medium": "ggml-medium-q5_0.bin", "large-v3-turbo": "ggml-large-v3-turbo-q5_0.bin"}
FACE_MODEL = "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx"
SIZES = {"9:16": (1080, 1920), "1:1": (1080, 1080), "16:9": (1920, 1080)}
COLORS = {"yellow": "&H0000E5FF&", "green": "&H0000FF7F&", "cyan": "&H00FFFF00&", "pink": "&H00B469FF&", "orange": "&H00007FFF&"}
LOOK_FOR = {
    "Everything": "funny, emotional, angry and otherwise interesting", "Funny": "funniest (jokes, laughter, absurd moments)",
    "Angry": "angriest (rants, arguments, rage)", "Emotional": "most emotional", "Exciting": "most exciting, high-energy",
    "Hot takes": "most surprising or controversial opinion", "Useful": "most useful and informative"}


def log(text):
    print(text, flush=True)


TIMES, CLOCK = {}, threading.Lock()


@contextmanager
def timed(step):
    """Adds up how long each kind of work took; shown at the end of the log."""
    began = time.time()
    try:
        yield
    finally:
        with CLOCK:
            TIMES[step] = TIMES.get(step, 0) + time.time() - began


def tell(pct, text):
    print("@" + json.dumps({"pct": round(pct, 1), "text": text}), flush=True)


def fetch(url, path, label):
    """Download a file with progress; a half-finished file is never left under the real name."""
    part = Path(str(path) + ".part")
    with urllib.request.urlopen(url, timeout=60) as r, open(part, "wb") as f:
        total, done, shown = int(r.headers.get("Content-Length") or 0), 0, 0.0
        while chunk := r.read(1 << 20):
            f.write(chunk)
            done += len(chunk)
            if total and time.time() - shown > 0.4:
                shown = time.time()
                tell(done / total * 100, f"{label} (first time only)")
    part.replace(path)


# ------------------------------------------------------------------ sound
def probe(video):
    r = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:format=duration",
             "-of", "json", video])
    data = json.loads(r.stdout or "{}")
    if not data.get("streams"):
        sys.exit("ERROR: this file has no video in it, or it is damaged.")
    s = data["streams"][0]
    return int(s["width"]), int(s["height"]), float(data.get("format", {}).get("duration") or 0)


def loudness(wav):
    """Loudness of every second, from 0 to 1, and the seconds that stand out."""
    import numpy as np
    levels = []
    with wave.open(str(wav)) as w:
        while raw := w.readframes(w.getframerate()):
            x = np.frombuffer(raw, np.int16).astype(np.float32)
            levels.append(float(20 * np.log10(np.sqrt(np.mean(x * x)) / 32768 + 1e-5)))
    if not levels:
        return [], []
    a = np.array(levels)
    lo, hi = np.percentile(a, 5), a.max()
    shape = np.clip((a - lo) / max(hi - lo, 1), 0, 1)
    # louder than the minute around it, so a stream that is loud all the time still works
    peaks, last = [], -99
    if len(a) >= 10:
        usual = np.array([np.median(a[max(0, i - 30):i + 31]) for i in range(len(a))])
        jump = a - usual
        limit = max(4.0, float(np.percentile(jump, 95)))
        for i in np.flatnonzero(jump >= limit):
            if i - last > 20:
                peaks.append(int(i))
                last = i
    size = max(1, len(shape) // 480)
    return [round(float(shape[i:i + size].max()), 3) for i in range(0, len(shape), size)], peaks


# ------------------------------------------------------------------ speech to text
def adopt_old_whisper():
    """Reuse whisper and its models from an earlier version's folder."""
    for base in (core.HERE.parents[1], core.HERE.parents[2]):
        for old in [*base.glob("*/whisper"), *base.glob("*/*/whisper")]:
            if old.is_dir() and any(old.rglob("whisper-cli.exe")):
                log(f"Reusing whisper from {old}")
                shutil.copytree(old, core.WHISPER, dirs_exist_ok=True)
                return


def whisper_cli():
    def look():
        return next((p for n in ("whisper-cli.exe", "whisper-cli") for p in core.WHISPER.rglob(n) if p.is_file()), None)
    if not look() and core.WINDOWS:
        adopt_old_whisper()
        if not look():
            archive = core.WHISPER / "whisper.zip"
            fetch(WHISPER_ZIP, archive, "Getting the speech engine")
            with zipfile.ZipFile(archive) as z:
                z.extractall(core.WHISPER)
            archive.unlink()
    return look()


def join_tokens(data):
    """whisper.cpp gives pieces of words; only a leading space starts a new word."""
    words = []
    for seg in data.get("transcription", []):
        fresh = True
        for tok in seg.get("tokens", []):
            raw = tok.get("text", "")
            text = raw.strip()
            if text.startswith("[_") or not text:
                fresh = fresh or raw.startswith(" ")
                continue
            begin, end = (tok.get("offsets", {}).get(k, 0) / 1000 for k in ("from", "to"))
            if fresh or raw.startswith(" ") or not words:
                words.append({"start": begin, "end": end, "word": text, "p": float(tok.get("p", 1))})
                fresh = False
            else:
                words[-1]["word"] += text
                words[-1]["end"] = end
                words[-1]["p"] = min(words[-1]["p"], float(tok.get("p", 1)))
    return words


LANGUAGE = {}   # what the first listen heard, so short pieces aren't mistaken for another language


def on_gpu(wav, size, note="Listening to the video"):
    cli = whisper_cli()
    if not cli:
        raise RuntimeError("the GPU speech engine isn't available here")
    model = core.WHISPER / GGML[size]
    if not model.exists() or model.stat().st_size < 10_000_000:
        fetch(f"https://huggingface.co/ggerganov/whisper.cpp/resolve/main/{GGML[size]}", model, "Getting the speech model")
    out = wav.with_name(wav.stem + "-speech")
    tell(0, note)
    proc = subprocess.Popen([str(cli), "-m", str(model), "-f", str(wav), "-ojf", "-of", str(out), "-l", LANGUAGE.get("code", "auto"), "-mc", "0",
                             "-t", str(min(os.cpu_count() or 8, 8)), "-pp"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace", creationflags=core.NOWIN)
    tail = []
    for line in proc.stdout:
        if m := re.search(r"progress\s*=\s*(\d+)%", line):
            tell(int(m.group(1)), note)
        else:
            tail = (tail + [line.strip()])[-4:]
    if proc.wait():
        raise RuntimeError("whisper stopped: " + " / ".join(tail))
    data = json.loads(Path(str(out) + ".json").read_text(encoding="utf-8", errors="replace"))
    if (code := (data.get("result") or {}).get("language")):
        LANGUAGE.setdefault("code", code)
    return join_tokens(data)


def on_gpu_many(wavs, size, note):
    """Several short files in one go, so the speech model is loaded once. Gives [(words, language)], None where it failed."""
    cli, model = whisper_cli(), core.WHISPER / GGML[size]
    if not cli or not model.exists():
        return [None] * len(wavs)                      # one by one also handles the download
    outs = [w.with_name(w.stem + "-many") for w in wavs]
    files = [x for w, o in zip(wavs, outs) for x in ("-f", w, "-of", o)]
    run([cli, "-m", model, *files, "-ojf", "-l", "auto", "-mc", "0", "-t", min(os.cpu_count() or 8, 8)])
    found = []
    for o in outs:
        data = core.read_json(str(o) + ".json")
        found.append((join_tokens(data), (data.get("result") or {}).get("language", "")) if isinstance(data, dict) and "transcription" in data else None)
    return found


def on_cpu(wav, size, note="Listening on the processor (slower)"):
    import numpy as np
    from faster_whisper import BatchedInferencePipeline, WhisperModel
    tell(0, note)
    with wave.open(str(wav)) as w:
        audio = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    model = WhisperModel(size, device="cpu", compute_type="int8", cpu_threads=os.cpu_count() or 8)
    parts, info = BatchedInferencePipeline(model).transcribe(audio, batch_size=16, word_timestamps=True, vad_filter=True,
                                                                language=LANGUAGE.get("code"))
    LANGUAGE.setdefault("code", info.language)
    words = []
    for s in parts:
        words += [{"start": float(w.start), "end": float(w.end), "word": w.word.strip(), "p": float(w.probability)} for w in s.words or []]
        tell(s.end / max(info.duration, 1) * 100, note)
    return words


def plain(word):
    return re.sub(r"[^\w']", "", word.lower())


def find_loops(words):
    """Speech recognition sometimes gets stuck and invents the same phrase again and again.
    Returns the words with every repeated phrase kept once, and the stretches [start, end] where it was stuck."""
    # the same sentence over and over with other bits in between
    lines, seen, kept, stuck = split(words), {}, [], []
    for line in lines:
        seen.setdefault(" ".join(plain(w["word"]) for w in line), []).append(line[0]["start"])
    for line in lines:
        key, at = " ".join(plain(w["word"]) for w in line), line[0]["start"]
        close = [t for t in seen[key] if abs(t - at) < 45]
        if len(line) >= 3 and len(close) >= 4:
            stuck.append([at, line[-1]["end"]])
            if any(t < at for t in close):
                continue
        kept += line
    # the same few words directly after each other
    words = kept
    keys, out, i = [plain(w["word"]) for w in words], [], 0
    while i < len(words):
        for n in range(1, 13):
            phrase, times = keys[i:i + n], 1
            while len(phrase) == n and keys[i + times * n:i + (times + 1) * n] == phrase:
                times += 1
            last = words[min(i + times * n, len(words)) - 1]["end"]
            if times >= 4 and n >= 3 or times >= 8 and last - words[i]["start"] > 8:   # "no no no no" is real, 8 seconds of it isn't
                stuck.append([words[i]["start"], last])
                out += words[i:i + n]
                i += times * n
                break
        else:
            out.append(words[i])
            i += 1
    return out, join_spans(stuck, 12)


def join_spans(spans, gap):
    out = []
    for a, b in sorted(spans):
        if out and a - out[-1][1] <= gap:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def fix_words(words, rules):
    """Replace misheard words, from a setting like "Chad = chat, Jinxy = Jynxzi"."""
    swap = {}
    for rule in rules.split(","):
        wrong, _, right = rule.partition("=")
        if wrong.strip() and right.strip():
            swap[wrong.strip().lower()] = right.strip()
    out, sentence_start = [], True
    for w in words:
        m = re.fullmatch(r"(\W*)(.*?)((?:'s)?\W*)", w["word"], re.S)
        if m and (right := swap.get(m[2].lower())):
            if sentence_start:
                right = right[0].upper() + right[1:]
            w = {**w, "word": m[1] + right + m[3]}
        sentence_start = w["word"].endswith((".", "!", "?"))
        out.append(w)
    return out


def tidy(heard, rules):
    before = heard["words"]
    words = fix_words(find_loops(before)[0], rules)
    if len(words) < len(before):
        log(f"Removed {len(before) - len(words)} words that speech recognition had repeated by mistake")
    return {**heard, "words": words, "sentences": sentences(words)}


def split(words):
    out, cur = [], []
    for w in words:
        if cur and w["start"] - cur[-1]["end"] > 2:
            out.append(cur); cur = []
        cur.append(w)
        if len(cur) >= 24 or w["word"].endswith((".", "!", "?")):
            out.append(cur); cur = []
    if cur:
        out.append(cur)
    return out


def sentences(words):
    """Lines of speech. "fresh" marks a real beginning, not the middle of a long sentence."""
    lines, out = split(words), []
    for i, c in enumerate(lines):
        last = lines[i - 1][-1] if i else None
        fresh = not last or last["word"].endswith((".", "!", "?")) or c[0]["start"] - last["end"] > 1
        out.append({"start": c[0]["start"], "end": c[-1]["end"], "text": " ".join(w["word"] for w in c), "fresh": fresh})
    return out


# ------------------------------------------------------------------ checking the transcript
def second_tries(size):
    """Other models to use where the first one failed, on the graphics card and then with a separate engine."""
    other = "medium" if size != "medium" else "large-v3-turbo"
    backup = "small" if size != "small" else "medium"
    tries = [(f"{other} model", lambda wav, note: on_gpu(wav, other, note)),
             (f"{backup} model, other engine", lambda wav, note: on_cpu(wav, backup, note))]
    if groq.key():
        tries.append(("Groq backup", lambda wav, note: (tell(50, note + ", with Groq"), groq.listen(wav, LANGUAGE.get("code", "")))[1]))
    return tries


def speech_seconds(audio):
    """Seconds of real talking in a piece of sound, or None if that can't be measured."""
    try:
        from faster_whisper.vad import get_speech_timestamps
        return sum(p["end"] - p["start"] for p in get_speech_timestamps(audio)) / 16000
    except Exception as e:
        log(f"Couldn't check for speech: {str(e)[:120]}")
        return None


def problem(words, talking, seconds):
    """What is wrong with a transcript of a short piece, or "" when it looks right."""
    if find_loops(words)[1]:
        return "it got stuck too"
    if not words:
        return "" if talking is not None and talking < 1.5 else "it heard nothing"
    if len(words) / max(seconds, 1) > 7:
        return "too many words for the time"
    if sum(w.get("p", 1) for w in words) / len(words) < 0.35:
        return "it was guessing"
    if talking and talking > 6 and len(words) / talking < 0.4:
        return "it missed most of the speech"
    return ""


def check_words(wav, words, size):
    """Find where speech recognition got stuck or skipped talking, and listen there again with other models.
    Returns the repaired words and the stretches that are still unclear."""
    import numpy as np
    with wave.open(str(wav)) as w:
        sound = np.frombuffer(w.readframes(w.getnframes()), np.int16)
    total = len(sound) / 16000

    def piece(a, b):
        return sound[int(a * 16000):int(b * 16000)]
    bad = find_loops(words)[1]
    edges = [0.0] + [t for w in words for t in (w["start"], w["end"])] + [total]
    for a, b in zip(edges[::2], edges[1::2]):          # long silences in the transcript: was somebody talking?
        if b - a > 12 and (speech_seconds(piece(a, b).astype(np.float32) / 32768) or 0) > 4:
            bad.append([a, b])
    bad, unclear = join_spans(bad, 3), []
    if bad:
        log(f"{len(bad)} part(s) of the transcript look wrong, listening there again")
    broken = set()
    for i, (a, b) in enumerate(bad):
        note = f"Checking unclear speech, part {i + 1} of {len(bad)}"
        begin, stop = max(0, a - 1.5), min(total, b + 1.5)
        clip = wav.with_name(f"again{i}.wav")
        with wave.open(str(clip), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
            w.writeframes(piece(begin, stop).tobytes())
        talking = speech_seconds(piece(a, b).astype(np.float32) / 32768)
        best = None
        for name, hear in second_tries(size):
            if name in broken:
                continue
            try:
                got = hear(clip, note)
            except Exception as e:                      # not installed, no internet...: don't try it for every part
                log(f"The {name} can't be used: {str(e)[:160]}")
                broken.add(name)
                continue
            got = [{**w, "start": round(w["start"] + begin, 3), "end": round(w["end"] + begin, 3)} for w in got]
            got = [w for w in got if a - 0.05 <= (w["start"] + w["end"]) / 2 <= b + 0.05]
            wrong = problem(got, talking, b - a)
            log(f"  {core_time(a)} to {core_time(b)}, {name}: {wrong or 'fixed'}")
            if not wrong:
                best = got
                break
        if best is None:
            unclear.append([round(a, 2), round(b, 2)])
        else:
            words = sorted([w for w in words if not a - 0.05 <= (w["start"] + w["end"]) / 2 <= b + 0.05] + best,
                           key=lambda w: w["start"])
        clip.unlink(missing_ok=True)
    return words, unclear


def core_time(t):
    return f"{int(t) // 3600}:{int(t) // 60 % 60:02}:{int(t) % 60:02}"


def listen(video, size, rules=""):
    """Words, sentences, loudness and loud moments; remembered for next time."""
    cache = core.PROJECTS / f"{core.key_of(video)}-{size}.speech2.json"
    saved = core.read_json(cache)
    if saved and "unclear" in saved and not (saved["unclear"] and groq.key() and not saved.get("groq")):   # a new key gets a chance
        log("Using the saved transcript")
        return tidy(saved, rules)
    tell(0, "Reading the sound")
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "sound.wav"
        r = run(["ffmpeg", "-y", "-loglevel", "error", "-i", video, "-vn", "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", wav])
        if r.returncode:
            log("This video has no sound: " + r.stderr[-200:])
            return {"words": [], "sentences": [], "loudness": [], "peaks": []}
        shape, peaks = loudness(wav)
        heard_from = time.time()
        log(f"{len(peaks)} loud moments")
        if saved:                                      # heard by an earlier version, only needs the check
            words = saved["words"]
        else:
            try:
                words = on_gpu(wav, size)
            except Exception as e:
                log(f"Not using the graphics card: {e}")
                words = on_cpu(wav, size)
        unclear = []
        TIMES["listening"] = time.time() - heard_from
        try:
            with timed("checking the transcript"):
                words, unclear = check_words(wav, words, size)
        except Exception as e:                         # the check must never cost a good transcript
            log(f"Couldn't check the transcript: {e}")
    result = {"words": words, "sentences": [], "loudness": shape, "peaks": peaks, "unclear": unclear, "groq": bool(groq.key()) and not groq.TROUBLE}
    core.write_json(cache, result)
    return tidy(result, rules)


# ------------------------------------------------------------------ choosing moments
def ollama(path, body=None, timeout=1800):
    data = json.dumps(body).encode() if body is not None else None
    return urllib.request.urlopen(urllib.request.Request(OLLAMA + path, data, {"Content-Type": "application/json"}), timeout=timeout)


def installed_models():
    with ollama("/api/tags", timeout=5) as r:
        return [m["name"] for m in json.load(r).get("models", [])]


def ready_ollama(model):
    try:
        have = installed_models()
    except OSError:
        exe = shutil.which("ollama") or Path(os.getenv("LOCALAPPDATA", "")) / "Programs/Ollama/ollama.exe"
        if not Path(exe).exists():
            raise RuntimeError("Ollama isn't installed. Run setup.bat (or install-tools.bat) in the Clipwich folder.")
        tell(0, "Starting the AI")
        subprocess.Popen([str(exe), "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=core.NOWIN | getattr(subprocess, "DETACHED_PROCESS", 0) if core.WINDOWS else 0)
        for _ in range(30):
            time.sleep(1)
            try:
                have = installed_models()
                break
            except OSError:
                continue
        else:
            raise RuntimeError("Ollama didn't start. Open the Ollama app and try again.")
    if model not in have and model + ":latest" not in have:
        with ollama("/api/pull", {"model": model}, 3600) as r:
            for line in r:
                d = json.loads(line)
                if d.get("error"):
                    raise RuntimeError(d["error"])
                if d.get("total"):
                    tell(d.get("completed", 0) / d["total"] * 100, f"Getting the AI model {model} (first time only)")


HOOK = ("at most 6 words shown on screen at the start, for somebody who has never seen this stream: what is about to happen, or a question "
        "that is answered later. In your own words, never a quote, because the transcript has misheard words. It has to make sense by itself, "
        "without swearing or anything that sounds hateful, violent or political out of context.")


def ask(model, lines, want, length):
    props = {"start": {"type": "number"}, "end": {"type": "number"},
             "type": {"type": "string", "enum": ["funny", "emotional", "angry", "interesting"]},
             "title": {"type": "string"}, "hook": {"type": "string"}, "reason": {"type": "string"}, "score": {"type": "number"},
             "mood": {"type": "string", "enum": ["none", "warm", "calm", "tense", "playful"]}}
    schema = {"type": "object", "required": ["clips"], "properties": {"clips": {
        "type": "array", "items": {"type": "object", "required": list(props), "properties": props}}}}
    prompt = (f"Find up to 8 of the {want} moments in this video transcript, for TikTok, Reels and Shorts. Each must make sense "
              f"on its own and last {length[0]}-{length[1]} seconds, so it spans several lines. Start on a strong hook and end on a "
              "finished sentence. [LOUD] marks shouting or laughter, often a good reaction. title = short post title without swear words. "
              f"hook = {HOOK} Write title and hook in the transcript's language. "
              "mood = quiet background music that would help: warm for heartfelt moments, calm for stories and thoughts, tense for a slow "
              "build-up, playful for a silly story, none for shouting, fast talk, quick jokes and most gaming reactions. "
              "reason = one short sentence on why people keep watching. score = whole number 0-100, be strict. "
              "Times are in seconds.\n\n" + "\n".join(lines))
    body = {"model": model, "messages": [{"role": "user", "content": prompt}], "format": schema, "stream": False,
            "think": "low" if model.startswith("gpt-oss") else False, "keep_alive": "10m",
            "options": {"num_ctx": 16384, "temperature": 0.2}}
    with ollama("/api/chat", body) as r:
        return json.loads(json.load(r)["message"]["content"])["clips"]


def new_words(model, text):
    """A new title and opening text for a clip whose old ones came from invented speech."""
    props = {"title": {"type": "string"}, "hook": {"type": "string"}}
    ready_ollama(model)
    body = {"model": model, "stream": False, "think": "low" if model.startswith("gpt-oss") else False, "keep_alive": "10m",
            "format": {"type": "object", "required": list(props), "properties": props}, "options": {"num_ctx": 4096, "temperature": 0.2},
            "messages": [{"role": "user", "content": "This is said in a short gaming clip. Write title = a short post title without swear words, and hook = "
                          + HOOK + " Use only what really happens, in the same language.\n\n" + text}]}
    with ollama("/api/chat", body, 300) as r:
        got = json.loads(json.load(r)["message"]["content"])
    return str(got["title"]).strip()[:100], str(got["hook"]).strip()[:60]


def weak(hook, text):
    """Why an opening text shouldn't be used as it is, or nothing."""
    plain = lambda t: " ".join(re.sub(r"[^\w ]", " ", t.lower().replace("'", "")).split())
    h = plain(hook)
    if not h:
        return "empty"
    if polite.rude(hook):
        return "rude"
    if len(h.split()) >= 3 and f" {h} " in f" {plain(text)} ":
        return "only a quote"                           # quotes are where misheard words end up on screen
    return ""


def better_hooks(model, clips, heard):
    """Titles without swearing. An opening text that is rude, or a quote that nobody understands without the stream, is written again."""
    for c in clips:
        text = " ".join(x["text"] for x in heard["sentences"] if c["start"] - 0.5 <= x["start"] < c["end"])
        c["title"] = polite.first(c.get("title", ""), c.get("hook", ""), text[:60])
        if not text or not (why := weak(c.get("hook", ""), text)):
            continue
        try:
            with timed("writing better opening texts"):
                hook = new_words(model, text)[1]
        except (OSError, RuntimeError, ValueError, KeyError, TypeError, SystemExit) as e:
            log(f"Couldn't write a better opening text: {type(e).__name__} {str(e)[:100]}")
            hook = ""
        if weak(hook, text) in ("empty", "rude"):          # a second quote is still better than nothing
            hook = polite.first(hook, c["title"])[:60]
        log(f"Opening text was {why}, now: {hook}")
        c["hook"] = hook


def choose(found, heard, duration, length, count):
    """Snap to sentences, drop overlaps, best first."""
    lines, peaks, chosen = heard["sentences"], heard["peaks"], []
    for c in found:
        if any(c["start"] - 3 <= p <= c["end"] + 3 for p in peaks):
            c["score"] = min(100, c["score"] + 8)
    for c in sorted(found, key=lambda c: -c["score"]):
        begin = max(float(c["start"]), 0)
        near = [s["start"] for s in lines if s["fresh"] and abs(s["start"] - begin) < 6] or \
               [s["start"] for s in lines if abs(s["start"] - begin) < 3]     # a real beginning if there is one
        begin = min(near, key=lambda x: abs(x - begin), default=begin)
        end = min(max(float(c["end"]), begin + length[0]), begin + length[1])
        end = next((s["end"] for s in lines if s["start"] < end < s["end"] and s["end"] - end < 5), end) + 0.25
        end = min(end, duration)
        if end - begin < 3:
            continue
        if any(min(end, o["end"]) - max(begin, o["start"]) > 0.3 * min(end - begin, o["end"] - o["start"]) for o in chosen):
            continue
        chosen.append({**c, "start": round(begin, 2), "end": round(end, 2), "score": int(c["score"])})
    if count:
        return chosen[:count]
    return ([c for c in chosen if c["score"] >= 60] or chosen[:5])[:40]


def find(job):
    video, s = Path(job["video"]), job["settings"]
    duration = probe(video)[2]
    heard = listen(video, s["whisper"], s.get("fixes", ""))
    length = tuple(int(n) for n in s["length"].split("-"))
    want = s["custom"].strip() or LOOK_FOR.get(s["look_for"], LOOK_FOR["Everything"])
    found, note = [], ""
    if heard["sentences"]:
        try:
            ready_ollama(s["model"])
            blocks = {}
            for line in heard["sentences"]:
                loud = " [LOUD]" if any(line["start"] - 1 <= p <= line["end"] + 1 for p in heard["peaks"]) else ""
                blocks.setdefault(int(line["start"] // 900), []).append(f"[{line['start']:.0f}-{line['end']:.0f}] {line['text']}{loud}")
            for i, lines in enumerate(blocks.values()):
                tell(i / len(blocks) * 100, f"Choosing moments, part {i + 1} of {len(blocks)}")
                try:
                    with timed("choosing moments"):
                        got = ask(s["model"], lines, want, length)
                except (ValueError, KeyError) as e:   # one bad answer shouldn't lose the rest
                    log(f"Part {i + 1} gave no usable answer: {e}")
                    continue
                top = max((c["score"] for c in got), default=0)
                scale = 100 if top <= 1 else 10 if top <= 10 else 1
                found += [{**c, "score": c["score"] * scale} for c in got]
                log(f"Part {i + 1}: {len(got)} suggestions")
        except (OSError, RuntimeError) as e:
            log(f"AI problem: {e}")
            note = f"The AI wasn't available, so these are just the loudest moments. ({e})"
    if not found:
        note = note or "No clear moments in the speech, so these are the loudest ones."
        found = [{"start": max(0, p - length[0] * 0.6), "end": p + length[0] * 0.4, "type": "interesting", "title": "Loud moment",
                  "hook": "Wait for it", "reason": "The sound jumps here, often a reaction.", "score": 60} for p in heard["peaks"]]
    clips = choose(found, heard, duration, length, int(s["count"]))
    if not clips:
        sys.exit("ERROR: there is no speech and nothing loud in this video, so there was nothing to pick.")
    clips.sort(key=lambda c: c["start"])
    if any(c.get("mood") for c in clips):                # the AI chose these
        tell(100, "Checking the opening texts")
        better_hooks(s["model"], clips, heard)
    doubt = [c for c in clips if any(a < c["end"] and b > c["start"] for a, b in heard.get("unclear", []))]
    if doubt:
        note = (note + " " if note else "") + "Speech was hard to make out, so check the captions of: " + ", ".join(
            f"{c['title']} ({core_time(c['start'])})" for c in doubt[:6]) + "."
    tell(100, "Making previews")
    key = core.key_of(video)

    def thumb(item):
        i, c = item
        path = core.PROJECTS / f"{key}-{i}-{int(c['start'])}.jpg"
        run(["ffmpeg", "-y", "-loglevel", "error", "-ss", c["start"] + 2, "-i", video, "-frames:v", "1", "-vf", "scale=240:-2", path])
        c["thumb"] = str(path) if path.exists() else ""
        c["text"] = " ".join(x["text"] for x in heard["sentences"] if c["start"] - 0.5 <= x["start"] < c["end"])
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(thumb, enumerate(clips)))
    old = core.read_json(core.project_file(video), {})
    core.write_json(core.project_file(video), {"video": str(video), "duration": duration, "loudness": heard["loudness"],
                                               "moments": clips, "facecam": old.get("facecam"), "note": note, "rev": time.time()})
    log(f"Found {len(clips)} moments")


# ------------------------------------------------------------------ faces
class Faces:
    """YuNet when it can be fetched (it also finds turned and small faces), otherwise OpenCV's older detector."""
    def __init__(self):
        import cv2
        self.cv2, self.net, self.old = cv2, None, None
        path = core.DATA / "yunet.onnx"
        try:
            if not path.exists():
                fetch(FACE_MODEL, path, "Getting the face model")
            self.net = cv2.FaceDetectorYN.create(str(path), "", (640, 360), 0.7)
        except Exception as e:
            log(f"Using the basic face detector: {str(e)[:120]}")
            if hasattr(cv2, "CascadeClassifier"):
                old = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
                self.old = None if old.empty() else old

    def __call__(self, frame):
        """Faces as (x, y, w, h) fractions of the frame."""
        H, W = frame.shape[:2]
        size = (640, max(2, int(640 * H / W)))
        small = self.cv2.resize(frame, size)
        found = []
        if self.net:
            self.net.setInputSize(size)
            _, rows = self.net.detect(small)
            found = [r[:4] for r in rows] if rows is not None else []
        elif self.old:
            found = self.old.detectMultiScale(self.cv2.cvtColor(small, self.cv2.COLOR_BGR2GRAY), 1.15, 5, minSize=(30, 30))
        return [(float(x) / size[0], float(y) / size[1], float(w) / size[0], float(h) / size[1]) for x, y, w, h in found]


def follow(video, begin, end, crop, width):
    """Smooth crop positions [(seconds, x)] that keep the biggest face in view."""
    import cv2
    faces, cap, raw = Faces(), cv2.VideoCapture(str(video)), []
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    step = max(1, round(fps / 3))
    cap.set(cv2.CAP_PROP_POS_MSEC, begin * 1000)
    for n in range(int((end - begin) * fps)):
        if not cap.grab():
            break
        if n % step == 0:
            ok, frame = cap.retrieve()
            seen = faces(frame) if ok else []
            if seen:
                x, _, w, _ = max(seen, key=lambda f: f[2] * f[3])
                raw.append((n / fps, x + w / 2))
    cap.release()
    return smooth(raw, end - begin, crop, width)


def smooth(raw, seconds, crop, width):
    if not raw:
        return []
    points, at = [], None
    for i, (t, _) in enumerate(raw):
        near = sorted(c for _, c in raw[max(0, i - 2):i + 3])       # ignore a single wrong detection
        goal = min(max(near[len(near) // 2] * width - crop / 2, 0), width - crop)
        if at is None:
            at = goal
        elif abs(goal - at) > crop * 0.08:                           # stay still for small movements
            at += (goal - at) * 0.35
        points.append((t, at))
    path, k = [], 0
    for n in range(int(seconds * 30)):                               # one position per frame, so it glides
        t = n / 30
        while k + 1 < len(points) and points[k + 1][0] <= t:
            k += 1
        t0, x0 = points[k]
        t1, x1 = points[min(k + 1, len(points) - 1)]
        x = x0 if t1 <= t0 or t <= t0 else x0 + (x1 - x0) * min((t - t0) / (t1 - t0), 1)
        if not path or int(x) != path[-1][1]:
            path.append((round(t, 3), int(x)))
    return path


def find_facecam(video):
    """A small face that stays in the same corner is a face cam. Returns [x, y, w, h] fractions or None."""
    import cv2
    faces, cap, hits = Faces(), cv2.VideoCapture(str(video)), []
    seconds = cap.get(cv2.CAP_PROP_FRAME_COUNT) / max(cap.get(cv2.CAP_PROP_FPS), 1)
    for i in range(12):
        cap.set(cv2.CAP_PROP_POS_MSEC, seconds * (0.04 + i * 0.08) * 1000)
        ok, frame = cap.read()
        if ok:
            hits += [f for f in faces(frame) if f[2] < 0.25]
    cap.release()
    def near(a, b):
        return abs(a[0] - b[0]) < 0.06 and abs(a[1] - b[1]) < 0.08
    if not hits:
        return None
    best = max(hits, key=lambda a: sum(near(a, b) for b in hits))
    group = [b for b in hits if near(best, b)]
    if len(group) < 4:
        return None
    x, y, w, h = (sorted(g[i] for g in group)[len(group) // 2] for i in range(4))
    left, top = max(0, x - w * 0.9), max(0, y - h * 0.6)
    return [round(v, 4) for v in (left, top, min(w * 2.8, 1 - left), min(h * 2.4, 1 - top))]


# ------------------------------------------------------------------ export
def stamp(t):
    cs = int(round(max(t, 0) * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02}:{cs // 100 % 60:02}.{cs % 100:02}"


def clean(text):
    return re.sub(r"\s+", " ", text.replace("{", "(").replace("}", ")").replace("\\", "/")).strip()


def captions(words, begin, end, size, s, hook, hook_at=0.07):
    W, H = size
    base = W if W < H else H
    margin = int(H * {"low": 0.22, "middle": 0.45, "high": 0.68}[s["position"]])
    # hook_at is where the text box starts; a negative number is where it ends, so it grows upwards
    anchor, hook_margin = (8, int(H * hook_at)) if hook_at >= 0 else (2, int(H * (1 + hook_at)) + 14)
    lines = [f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Arial,{base // 13},&H00FFFFFF,&H00000000,&H00000000,-1,{3 if s["captions"] == "box" else 1},6,0,2,60,60,{margin},1
Style: Hook,Arial,{base // 18},&H00000000,&H00FFFFFF,&H00FFFFFF,-1,3,12,0,{anchor},80,80,{hook_margin},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"""]

    def add(a, b, style, text, height=0):
        lines.append(f"Dialogue: 0,{stamp(a - begin)},{stamp(min(b, end) - begin)},{style},,0,0,{height},,{text}")
    if hook:
        add(begin, begin + 4, "Hook", clean(hook))
    mine = [w for w in words if begin - 0.1 <= w["start"] < end] if s["captions"] != "none" else []
    # everybody has their own place and color, so two people talking at once are two captions
    room = int(base / 13 * 2.5)
    second = margin - room if s["position"] == "high" else margin + room
    others = [COLORS[c] for c in ("cyan", "pink", "green", "orange") if c != s["color"]]
    # "- Hello" is how speech recognition marks that somebody else talks; it isn't something to read
    mine = [{**w, "word": t} for w in mine if (t := w["word"].strip().lstrip("-\u2013\u2014").strip())]
    for person in sorted({w.get("who", 0) for w in mine}):
        words_of([w for w in mine if w.get("who", 0) == person], end, s, add, second if person else 0,
                 others[(person - 1) % len(others)] if person else "")
    return "\n".join(lines) + "\n"


def words_of(mine, end, s, add, height, color):
    """The captions of one person. Anybody but the streamer has colored text, with the spoken word in white."""
    groups = []
    for w in mine:   # up to 3 words, broken at pauses and sentence ends
        g = groups[-1] if groups else None
        if not g or len(g) == 3 or w["start"] - g[-1]["end"] > 0.7 or g[-1]["word"].endswith((".", "!", "?")):
            groups.append([w])
        else:
            g.append(w)
    for i, g in enumerate(groups):
        # never longer than the start of their next caption, or two would be stacked on screen
        limit = groups[i + 1][0]["start"] if i + 1 < len(groups) else end
        texts = [clean(w["word"]) for w in g]
        if s["captions"] != "highlight":
            add(g[0]["start"], min(g[-1]["end"], limit), "Cap", (f"{{\\c{color}}}" if color else "") + " ".join(texts), height)
            continue
        for n, w in enumerate(g):
            stop = g[n + 1]["start"] if n + 1 < len(g) else max(w["end"], w["start"] + 0.2)
            stop = min(stop, limit)
            if stop <= w["start"]:
                continue
            usual, now = (color, "&H00FFFFFF&") if color else ("&H00FFFFFF&", COLORS[s["color"]])
            add(w["start"], stop, "Cap", f"{{\\c{usual}}}" + " ".join(
                f"{{\\c{now}}}{t}{{\\c{usual}}}" if k == n else t for k, t in enumerate(texts)), height)


def pick_encoder():
    for name in ("h264_amf", "h264_nvenc", "h264_qsv"):   # try it for real: being listed doesn't mean it works
        if run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "color=s=640x360:d=0.2", "-c:v", name, "-f", "null", "-"]).returncode == 0:
            return name
    return "libx264"


QUALITY = {"h264_amf": ["-quality", "quality", "-rc", "cqp", "-qp_i", "18", "-qp_p", "20"],
           "h264_nvenc": ["-cq", "19", "-preset", "p5"], "h264_qsv": ["-global_quality", "19"],
           "libx264": ["-crf", "18", "-preset", "medium"]}


def hook_spot(video, begin, graph, H, tmp):
    """Highest place for the opening text where it doesn't cover a face."""
    try:
        import cv2
        faces, seen = Faces(), []
        for n, at in enumerate((0.3, 1.5, 3)):
            still = tmp / f"look{n}.jpg"
            run(["ffmpeg", "-y", "-loglevel", "error", "-ss", begin + at, "-i", video.resolve(), "-frames:v", "1", "-vf", graph, still], cwd=tmp)
            frame = cv2.imread(str(still))
            if frame is not None:
                seen += [(y - 0.1 * h, y + 1.1 * h) for _, y, _, h in faces(frame)]
    except Exception as e:
        log(f"Couldn't check where the face is: {str(e)[:120]}")
        return 0.07
    tall = 160 / H                                     # room for two lines
    for spot in (0.07, 0.03, 0.15, 0.25, 0.35, 0.45, 0.55):
        if all(spot + tall < top or spot > low for top, low in seen):
            return spot
    return 0.07


def render(video, words, clip, out, s, facecam, encoder, size):
    begin, end = float(clip["start"]), float(clip["end"])
    (W, H), (w, h) = SIZES[s["shape"]], size
    cover = "scale={0}:{1}:force_original_aspect_ratio=increase:flags=lanczos,crop={0}:{1},setsar=1"
    path, hook_at = [], None
    top = int(H * 0.4) // 2 * 2

    def stacked(box, n=0):
        x, y, fw, fh = box
        return (f"split[a{n}][b{n}];[a{n}]crop=iw*{fw}:ih*{fh}:iw*{x}:ih*{y},{cover.format(W, top)}[top{n}];"
                f"[b{n}]{cover.format(W, H - top)}[low{n}];[top{n}][low{n}]vstack,setsar=1")
    parts = []
    if s.get("track", True) and s["layout"] != "blur":
        try:
            import track
            with timed("face tracking"):
                parts = track.follow(video, begin, end - begin, size, facecam if s["layout"] == "facecam" else None, probe(video)[2])
        except Exception as e:                         # never lose a clip because of the tracking
            log(f"Face tracking didn't work here: {type(e).__name__} {str(e)[:120]}")
    if s["layout"] == "facecam" and parts:
        graphs = []
        for n, p in enumerate(parts):
            if p["mode"] == "cam":
                graphs.append(stacked(p["box"], n))
                continue
            # the streamer fills the screen, or there is no cam: one full picture
            cw, ch = (int(h * W / H), h) if w / h > W / H else (w, int(w * H / W))
            cw, ch = cw // 2 * 2, ch // 2 * 2
            middle = p["home"][0] + p["home"][2] / 2 if p["home"] else 0.5
            graphs.append(f"crop={cw}:{ch}:{int(min(max(middle * w - cw / 2, 0), w - cw))}:(ih-{ch})/2,scale={W}:{H}:flags=lanczos,setsar=1")
        if parts[0]["mode"] == "cam":
            hook_at = -top / H
        graph = graphs[0]
        if len(parts) > 1:
            log(f"The face cam moved {len(parts) - 1} time{'s' * (len(parts) > 2)} in this clip, following it")
            graph = (f"split={len(parts)}" + "".join(f"[s{n}]" for n in range(len(parts))) + ";" + ";".join(
                f"[s{n}]trim=start={p['from']}" + (f":end={p['to']}" if n < len(parts) - 1 else "") + f",setpts=PTS-STARTPTS,{graphs[n]}[o{n}]"
                for n, p in enumerate(parts)) + ";" + "".join(f"[o{n}]" for n in range(len(parts))) + f"concat=n={len(parts)}")
    elif s["layout"] == "facecam" and facecam:
        hook_at = -top / H                             # just above the line between face cam and game
        graph = stacked(facecam)
    elif s["layout"] == "blur":
        graph = (f"split[a][b];[a]{cover.format(W // 4, H // 4)},boxblur=10:2,scale={W}:{H}[bg];"
                 f"[b]scale={W}:{H}:force_original_aspect_ratio=decrease:flags=lanczos,setsar=1[fg];"
                 "[bg][fg]overlay=(W-w)/2:(H-h)/2")
    else:
        wide = w / h > W / H
        cw, ch = (int(h * W / H), h) if wide else (w, int(w * H / W))
        cw, ch = cw // 2 * 2, ch // 2 * 2
        if wide and parts:
            for p in parts:                            # glide with small movements, jump when the cam jumps
                spots = [(max(0, t - p["from"]), f[0] + f[2] / 2) for t, f in p["faces"]]
                path += [(round(t + p["from"], 3), x) for t, x in smooth(spots, p["to"] - p["from"], cw, w)]
        elif wide:
            path = follow(video, begin, end, cw, w)
        x = path[0][1] if path else (w - cw) // 2
        graph = f"crop={cw}:{ch}:{x}:(ih-{ch})/2,scale={W}:{H}:flags=lanczos,setsar=1"
    if s.get("voices", True) and s["captions"] != "none":
        try:
            import voices
            with timed("telling voices apart"):
                words = voices.label(video, begin, end, words, clip.get("voice"))
        except Exception as e:                         # captions without separate voices are better than none
            log(f"Couldn't tell the voices apart: {type(e).__name__} {str(e)[:120]}")
    hook = (clip.get("hook") or clip.get("title", "")) if s["hook"] else ""
    with tempfile.TemporaryDirectory() as tmp:   # ffmpeg runs in here, so no path needs escaping
        tmp = Path(tmp)
        if hook and hook_at is None:
            hook_at = hook_spot(video, begin, graph, H, tmp)
        (tmp / "subs.ass").write_text(captions(words, begin, end, (W, H), s, hook, hook_at or 0.07), encoding="utf-8")
        full = graph
        if len(path) > 1:
            (tmp / "moves.txt").write_text("".join(f"{t} crop x {x};\n" for t, x in path), encoding="utf-8")
            full = "sendcmd=f=moves.txt," + graph
        length = end - begin

        dry = out.with_suffix(".dry.m4a")

        def make(mix):
            sound, extra, second = ["-af", f"loudnorm=I=-14:TP=-1.5,afade=t=out:st={max(length - 0.3, 0)}:d=0.3"], [], []
            if mix:
                sound, extra = ["-filter_complex", music.graph(mix, length), "-map", "0:v:0", "-map", "[sound]"], music.arguments(mix)
                second = ["-map", "[dry]", "-t", length, "-c:a", "aac", "-b:a", "192k", dry.resolve()]      # its own sound, to change the music later
            return run(["ffmpeg", "-y", "-loglevel", "error", "-ss", begin, "-i", video.resolve(),
                     *extra, "-t", length,
                     "-vf", full + ",ass=subs.ass", *sound, "-ar", "48000", "-c:v", encoder, *QUALITY[encoder], "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                     "-c:a", "aac", "-b:a", "192k", out.resolve(), *second], cwd=tmp)
        mix, why = None, ""
        try:
            mix, why = music.choose(clip, s, video, words)
        except Exception as e:                         # a clip without music is better than no clip
            log(f"Couldn't choose music: {type(e).__name__} {str(e)[:120]}")
        with timed("making the video"):
            r = make(mix)
            if r.returncode and mix:
                log("The music couldn't be added, making this clip without it")
                mix = None
                dry.unlink(missing_ok=True)
                r = make(None)
        clip["mix"] = mix
        if mix:
            log(f"Music: {mix['track'].split(':', 1)[1]}")
        elif why:
            log(f"No music: {why}")
    if r.returncode:
        out.unlink(missing_ok=True)
        raise RuntimeError(" ".join(core.clean_lines(r.stderr))[-300:] or "ffmpeg stopped without saying why")
    run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "1", "-i", out, "-frames:v", "1", "-q:v", "3", out.with_suffix(".jpg")])
    out.with_suffix(".txt").write_text(f"{clip.get('title', '')}\n\n#{clip.get('type', 'clip')} #shorts #clips\n", encoding="utf-8")


def safe(text, limit=60):
    return re.sub(r"\s+", " ", re.sub(r'[<>:"/\\|?*\x00-\x1f#%&{}]', "", text)).strip(" .")[:limit].strip(" .") or "clip"


def export(job):
    from recheck import save_recipe
    video, s, clips = Path(job["video"]), job["settings"], job["clips"]
    w, h, _ = probe(video)
    if min(w, h) < 1080:
        log(f"The video is only {w}x{h}, so clips will look soft.")
    words = listen(video, s["whisper"], s.get("fixes", ""))["words"] if s["captions"] != "none" else []
    facecam = job.get("facecam")
    if s["layout"] == "facecam" and not facecam:
        tell(0, "Looking for the face cam")
        facecam = find_facecam(video)
        if not facecam:
            log("No fixed face cam found, looking for the streamer in each clip.")
    if s["layout"] != "blur":
        Faces()   # fetch the face model once, before several clips need it
    if words and s.get("voices", True):
        try:
            import voices
            tell(0, "Learning the streamer's voice")
            with timed("telling voices apart"):
                voice = voices.host(video, words)
            clips = [{**c, "voice": voice} for c in clips]
        except Exception as e:
            log(f"Couldn't learn the streamer's voice: {type(e).__name__} {str(e)[:120]}")
    encoder = pick_encoder()
    log(f"Exporting with {encoder}" + (" (processor)" if encoder == "libx264" else " (graphics card)"))
    folder = core.CLIPS / safe(video.stem)
    folder.mkdir(parents=True, exist_ok=True)
    tell(0, f"Exporting {len(clips)} clip{'s' * (len(clips) > 1)}")
    done, failed, lock = 0, 0, threading.Lock()

    def one(clip):
        nonlocal done, failed
        out = folder / f"{safe(clip.get('title', 'clip'))} {int(clip['start'])}s.mp4"
        try:
            render(video, words, clip, out, s, facecam, encoder, (w, h))
            save_recipe(out, video, words, clip, s, facecam)
            music.store(out, clip["mix"], out.with_suffix(".dry.m4a"))
            out.with_suffix(".dry.m4a").unlink(missing_ok=True)
            log(f"Saved {out.name}")
            if s.get("covers", True):
                try:
                    import cover
                    with timed("making the thumbnail"):
                        cover.after_export(out, video, float(clip["start"]), float(clip["end"]), facecam, clip, log)
                except Exception as e:                 # the clip itself is fine
                    log(f"Couldn't make a thumbnail: {type(e).__name__} {str(e)[:120]}")
        except Exception as e:
            failed += 1
            log(f"Could not export {out.name}: {e}")
        with lock:
            done += 1
            tell(done / len(clips) * 100, f"Exported {done} of {len(clips)}")
    with ThreadPoolExecutor(2 if encoder == "libx264" else 3) as pool:
        list(pool.map(one, clips))
    if failed:
        sys.exit(f"ERROR: {failed} of {len(clips)} clips couldn't be exported. The log says why.")


def facecam(job):
    tell(0, "Looking for the face cam")
    box = find_facecam(Path(job["video"]))
    if not box:
        sys.exit("ERROR: no face cam found. Draw the box yourself instead.")
    print("@" + json.dumps({"facecam": box}), flush=True)


def check(job):
    def line(name, ok, detail=""):
        log(f"{'OK     ' if ok else 'PROBLEM'}  {name}  {detail}")
    for name, tool in (("FFmpeg", "ffmpeg"), ("FFprobe", "ffprobe"), ("Deno, for YouTube", "deno")):
        line(name, bool(shutil.which(tool)), shutil.which(tool) or "missing, run setup.bat (or install-tools.bat) in the Clipwich folder")
    r = run([core.PYTHON, "-m", "yt_dlp", "--version"])
    line("Downloader", r.returncode == 0, r.stdout.strip() or "missing, run setup.bat (or install-tools.bat) in the Clipwich folder")
    try:
        cli = whisper_cli()
        line("Speech on the graphics card", bool(cli), cli or "not available, the processor will be used")
    except Exception as e:
        line("Speech on the graphics card", False, e)
    try:
        faces = Faces()
        line("Face tracking", bool(faces.net or faces.old), "YuNet" if faces.net else "basic detector" if faces.old else "no detector")
    except Exception as e:
        line("Face tracking", False, e)
    try:
        import track
        eyes = track.Eyes()
        line("Streamer recognition", bool(eyes.id), "SFace" if eyes.id else "not available, faces are followed by position only")
    except Exception as e:
        line("Streamer recognition", False, e)
    try:
        import voices
        voices.models()
        line("Telling voices apart", True)
    except Exception as e:
        line("Telling voices apart", False, e)
    line("Video encoder", True, pick_encoder())
    log(f"{'OK     ' if groq.key() else 'OFF    '}  Groq backup for captions  {'key saved' if groq.key() else 'optional, add a key in Settings'}")
    try:
        model = job["settings"]["model"]
        have = installed_models()
        line("Ollama", True)
        line(f"AI model {model}", model in have, "" if model in have else "will be fetched the first time you find moments")
    except OSError:
        line("Ollama", False, "not running, it will be started when needed")


def hot(job):
    """Turn a moment that viewers already liked into one clip, starting and ending on whole sentences."""
    video, s, m = Path(job["video"]), job["settings"], job["moment"]
    duration = probe(video)[2]
    heard = listen(video, s["whisper"], s.get("fixes", ""))
    lines, at, until = heard["sentences"], m["at"], min(duration, m["at"] + m["length"])
    begin = max(0.0, at - 0.5)
    near = [x["start"] for x in lines if x["fresh"] and at - 5 < x["start"] < at + 2]
    begin = min(near, key=lambda x: abs(x - at), default=begin)
    end = next((x["end"] for x in lines if x["start"] < until < x["end"] and x["end"] - until < 6), until) + 0.3
    end = min(duration, max(end, begin + 5))
    text = " ".join(x["text"] for x in lines if begin - 0.5 <= x["start"] < end)
    title, hook = polite.first(m["title"] or "Popular moment"), ""
    if text:
        try:
            with timed("writing the title"):
                title, hook = new_words(s["model"], text)
            title, hook = polite.first(title), polite.tame(hook)
        except (OSError, RuntimeError, ValueError, KeyError) as e:
            log(f"Keeping Twitch's title: {str(e)[:120]}")
    key = core.key_of(video)
    thumb = core.PROJECTS / f"{key}-hot.jpg"
    run(["ffmpeg", "-y", "-loglevel", "error", "-ss", begin + 2, "-i", video, "-frames:v", "1", "-vf", "scale=240:-2", thumb])
    clip = {"start": round(begin, 2), "end": round(end, 2), "type": "interesting", "title": title, "hook": (hook or title)[:60], "score": 100,
            "reason": f"{m['views']:,} people watched this moment on Twitch.", "text": text, "thumb": str(thumb) if thumb.exists() else ""}
    core.write_json(core.project_file(video), {"video": str(video), "duration": duration, "loudness": heard["loudness"], "moments": [clip],
                                               "facecam": None, "note": "", "rev": time.time()})
    tell(100, "Moment ready")


def post(job):
    import post as p
    try:
        p.suggest(job)
    except (ValueError, KeyError, TypeError) as e:
        log(f"Unusable answer: {e}")
        sys.exit("ERROR: The AI's answer wasn't usable. Try again.")
    except (OSError, RuntimeError) as e:
        sys.exit(f"ERROR: The AI couldn't write ideas: {e}")


def recheck(job):
    import recheck as r
    r.recheck(job)


if __name__ == "__main__":
    sys.modules["engine"] = sys.modules["__main__"]   # recheck.py uses this same copy
    core.prepare()
    started = time.time()
    task = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    {"find": find, "export": export, "facecam": facecam, "check": check, "recheck": recheck, "post": post, "hot": hot}[task["task"]](task)
    if TIMES:
        def spent(t):
            return f"{int(t) // 60} min {int(t) % 60} s" if t >= 60 else f"{t:.0f} s"
        log("Time: " + spent(time.time() - started) + " in total. " + ", ".join(f"{k} {spent(v)}" for k, v in sorted(TIMES.items(), key=lambda x: -x[1]))
            + (" (several clips run at once, so these add up to more)" if sum(TIMES.values()) > time.time() - started else ""))
