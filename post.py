"""Getting a clip onto TikTok and YouTube Shorts: suggested texts, opening the upload page, remembering what was posted.

The person always presses Publish. YouTube and TikTok keep videos private when an app they haven't approved posts by itself."""
import hashlib, json, re, time, webbrowser
from pathlib import Path
import core

POSTS = core.DATA / "posts"
PAGES = {"youtube": "https://www.youtube.com/upload", "tiktok": "https://www.tiktok.com/tiktokstudio/upload"}   # never taken from the window
STREAMERS = POSTS / "streamers.json"


def name_of(clip):
    return str(Path(clip).resolve().relative_to(core.CLIPS.resolve())).replace("\\", "/")


def file_of(clip, kind):
    return POSTS / f"{hashlib.md5(name_of(clip).encode()).hexdigest()[:20]}.{kind}.json"


def posted(clip):
    return (core.read_json(file_of(clip, "saved"), {}) or {}).get("posted", {})


def details(clip, settings):
    """Everything the Post window shows."""
    clip = Path(clip)
    ideas, saved = core.read_json(file_of(clip, "ideas")), core.read_json(file_of(clip, "saved"), {}) or {}
    note = clip.with_suffix(".txt")
    first = note.read_text(encoding="utf-8").split("\n")[0].strip() if note.exists() else ""
    if ideas and abs(ideas.get("mtime", 0) - clip.stat().st_mtime) > 2:
        ideas = None                                 # the clip was made again since, maybe with other words
    return {"path": str(clip), "title": first or re.sub(r" \d+s$", "", clip.stem), "ideas": ideas, "texts": saved.get("texts", {}),
            "posted": saved.get("posted", {}), "channel": settings.get("channel", ""),
            "streamer": (core.read_json(STREAMERS, {}) or {}).get(clip.parent.name, "")}


def save_streamer(folder, name):
    POSTS.mkdir(parents=True, exist_ok=True)
    core.write_json(STREAMERS, {**(core.read_json(STREAMERS, {}) or {}), folder: str(name).strip()[:60]})


def save(clip, texts=None, streamer=None, posted=None):
    POSTS.mkdir(parents=True, exist_ok=True)
    if streamer is not None:                         # the same for every clip of this stream
        save_streamer(Path(clip).parent.name, streamer)
    data = core.read_json(file_of(clip, "saved"), {}) or {}
    if texts is not None:
        data["texts"] = {k: str(v)[:5000] for k, v in texts.items() if k in ("title", "description", "caption")}
    for site, yes in (posted or {}).items():
        if site in PAGES:
            done = data.setdefault("posted", {})
            done.pop(site, None)
            if yes:
                done[site] = time.time()
    core.write_json(file_of(clip, "saved"), data)


def open_page(site):
    webbrowser.open(PAGES[site])


# ------------------------------------------------------------------ in the engine: asking the AI for texts
def tags_of(items, most=5):
    out = []
    for t in items or []:
        t = re.sub(r"[^\w]", "", str(t)).lower()
        if t and len(t) <= 30 and t not in out:
            out.append(t)
    return out[:most]


def suggest(job):
    import engine, recheck
    clip, model = Path(job["video"]), job["settings"]["model"]
    engine.tell(5, "Writing post ideas")
    recipe = core.read_json(recheck.recipe_file(clip), {}) or {}
    words = recipe.get("words")
    if not words:
        words = recheck.info_of(clip, recheck.projects(), job["settings"]).get("words") or []
        words = engine.find_loops(words)[0]
    said = " ".join(w["word"] for w in engine.fix_words(words, job["settings"].get("fixes", "")))[:4000]
    title, streamer = job.get("title", ""), job.get("streamer", "")
    if not said and not title:
        sys_exit("There is nothing said in this clip to write about.")
    props = {"titles": {"type": "array", "items": {"type": "string"}, "minItems": 3, "maxItems": 3}, "description": {"type": "string"},
             "caption": {"type": "string"}, "hashtags": {"type": "array", "items": {"type": "string"}}}
    prompt = ("Write post texts for a short vertical gaming clip on YouTube Shorts and TikTok.\n"
              "titles = 3 different titles of at most 70 characters: one that makes people curious, one with the funniest or strongest quote, "
              "one that plainly says what happens. description = one or two sentences for YouTube. caption = one short, casual line for TikTok. "
              "hashtags = 3 to 5 single words that fit, without #.\n"
              "Only use what is really said or named below. Never invent events, never promise something the clip doesn't show, "
              "no ALL CAPS, no hashtags inside the titles. Use the language that is spoken.\n\n"
              f"Streamer: {streamer or 'unknown, so do not name anyone as the streamer'}\nWorking title: {title}\nWhat is said: {said or '(nothing)'}")
    engine.ready_ollama(model)
    engine.tell(30, "Writing post ideas")
    body = {"model": model, "stream": False, "think": "low" if model.startswith("gpt-oss") else False, "keep_alive": "10m",
            "format": {"type": "object", "required": list(props), "properties": props}, "options": {"num_ctx": 8192, "temperature": 0.7},
            "messages": [{"role": "user", "content": prompt}]}
    with engine.ollama("/api/chat", body, 600) as r:
        got = json.loads(json.load(r)["message"]["content"])

    def line(text, most):
        return re.sub(r"\s+", " ", re.sub(r"#\w+", "", str(text))).strip(' "')[:most].strip()
    titles = list(dict.fromkeys(t for t in (line(t, 95) for t in got["titles"]) if t))[:3]
    if not titles:
        sys_exit("The AI gave no usable titles. Try again.")
    POSTS.mkdir(parents=True, exist_ok=True)
    core.write_json(file_of(clip, "ideas"), {"titles": titles, "description": str(got["description"]).strip()[:1500], "caption": line(got["caption"], 300),
                                             "tags": tags_of(got["hashtags"]), "mtime": clip.stat().st_mtime, "made": time.time()})
    engine.tell(100, "Post ideas ready")


def sys_exit(text):
    raise SystemExit("ERROR: " + text)
