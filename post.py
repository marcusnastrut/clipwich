"""Getting a clip onto TikTok and YouTube Shorts: suggested texts, opening the upload page, remembering what was posted.

The person always presses Publish. YouTube and TikTok keep videos private when an app they haven't approved posts by itself."""
import hashlib, json, re, time, webbrowser
from pathlib import Path
import core, polite, writer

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
    texts = dict(saved.get("texts", {}))
    if ideas:                                        # ideas from before 9.0 could swear; what the person typed is left alone
        if texts.get("title") in ideas["titles"]:
            texts["title"] = polite.first(texts["title"])
        ideas = {**ideas, "titles": list(dict.fromkeys(filter(None, map(polite.tame, ideas["titles"])))), "tags": [t for t in ideas["tags"] if not polite.rude(t)],
                 "description": tame_lines(ideas["description"]), "caption": polite.tame(ideas["caption"])}
    return {"path": str(clip), "title": polite.first(first, re.sub(r" \d+s$", "", clip.stem)), "ideas": ideas, "texts": texts,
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
def tame_lines(text):
    return "\n".join(filter(None, (polite.tame(l) for l in str(text).split("\n"))))


def tags_of(items, most=5):
    out = []
    for t in items or []:
        t = re.sub(r"[^\w]", "", str(t)).lower()
        if t and len(t) <= 30 and t not in out and not polite.rude(t):
            out.append(t)
    return out[:most]


def suggest(job):
    import engine, recheck
    clip = Path(job["video"])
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
    props = {"titles": {"type": "array", "items": {"type": "string"}}, "description": {"type": "string"},
             "caption": {"type": "string"}, "covers": {"type": "array", "items": {"type": "string"}}, "hashtags": {"type": "array", "items": {"type": "string"}}}
    ask = ("Write these for the clip below, in the language that is spoken in it.\n"
           "titles = 5 titles that are really different from each other: what is at stake, a question, the turning point, the reaction, the plain facts.\n"
           "description = two short sentences for YouTube: what is going on, then why it is worth watching. No hashtags.\n"
           "caption = one casual line for TikTok, different from the titles. No hashtags.\n"
           "covers = 3 different texts for the thumbnail, 2 to 4 short words each, readable at a glance, not the same as a title. ONE word in capitals.\n"
           "hashtags = 3 to 5 single words without #, the game and the topic first.\n\n"
           f"Streamer: {streamer or 'unknown, so do not name anyone as the streamer'}\nWorking title: {title}\nWhat is said: {said or '(nothing)'}")
    before = (core.read_json(file_of(clip, "ideas"), {}) or {}).get("titles", [])
    if before:
        ask += "\n\nThese were already suggested, so write other ones: " + "; ".join(before)
    engine.tell(30, "Writing post ideas")
    messages = [{"role": "system", "content": writer.STYLE}, {"role": "user", "content": ask}]
    for again in (False, True):
        got, by = writer.write(messages, props, job["settings"], engine.log)
        if again or not any(polite.rude(t) for t in (*got["titles"], *got.get("covers", []), got["description"], got["caption"])):
            break
        engine.log("The texts had swear words in them, asking for others")
        engine.tell(60, "Writing cleaner texts")
        messages += [{"role": "assistant", "content": json.dumps(got)},
                     {"role": "user", "content": "There are swear words in these. Write all of them again in friendly words that any site accepts."}]

    def line(text, most):
        return polite.tame(re.sub(r"\s+", " ", re.sub(r"#\w+", "", str(text))).strip(' "'))[:most].strip()
    clean = [t for t in got["titles"] if not polite.rude(t)]       # a repaired title reads worse than one that was fine
    titles = list(dict.fromkeys(t for t in (line(t, 95) for t in clean or got["titles"]) if t))[:5]
    if not titles:
        titles = [polite.first(title)]
    POSTS.mkdir(parents=True, exist_ok=True)
    core.write_json(file_of(clip, "ideas"), {"titles": titles, "description": tame_lines(got["description"])[:1500], "caption": line(got["caption"], 300),
                                             "tags": tags_of(got["hashtags"]), "mtime": clip.stat().st_mtime, "made": time.time(), "by": by,
                                             "covers": [t for t in (line(t, 40) for t in got.get("covers", []) if not polite.rude(t)) if t][:3]})
    engine.tell(100, "Post ideas ready")


def sys_exit(text):
    raise SystemExit("ERROR: " + text)
