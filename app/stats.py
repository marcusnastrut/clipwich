"""Numbers for the Analysis tab: which streamers are worth clipping, and how the person's own clips do.

Streamers come from Twitch. The person's own videos are read from their public pages, so no password or key is needed."""
import difflib, json, re, statistics, subprocess, threading, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
import core, post, twitch

FILE = core.DATA / "stats.json"
READING = threading.Lock()
PAGES = {"youtube": "https://www.youtube.com/@{}/shorts", "tiktok": "https://www.tiktok.com/@{}"}


# ------------------------------------------------------------------ who is worth clipping
def week(channel, back):
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    end = now - timedelta(days=7 * back)
    stamp = lambda t: t.isoformat().replace("+00:00", "Z")
    return twitch.get("clips", broadcaster_id=channel, first=20, started_at=stamp(end - timedelta(days=7)), ended_at=stamp(end))


def streamers(language="", game=""):
    live = twitch.streamers(language, game)[:20]
    with ThreadPoolExecutor(5) as pool:
        both = list(pool.map(lambda x: week(*x), [(s["id"], b) for s in live for b in (0, 1)]))
    rows = []
    for i, s in enumerate(live):
        now, before = (sum(c["view_count"] for c in part) for part in both[2 * i:2 * i + 2])
        rows.append({**s, "views": now, "before": before, "clips": len(both[2 * i]),
                     "change": round((now - before) / before * 100) if before >= 1000 else None,
                     "per": round(now / s["viewers"], 2) if s["viewers"] else 0})
    return {"rows": rows, "pick": best_pick(rows)}


def best_pick(rows):
    """Somebody whose clips are already watched a lot and are growing, with a reason in words."""
    seen = [r for r in rows if r["views"]]
    if len(seen) < 3:
        return None
    middle = statistics.median(r["views"] for r in seen)
    rising = [r for r in seen if r["views"] >= middle and (r["change"] or 0) >= 10]
    if rising:
        r = max(rising, key=lambda r: min(r["change"], 300))
        return {"id": r["id"], "name": r["name"], "why": f"Clips of {r['name']} got {r['change']}% more views than the week before, and already do better than most on this list."}
    r = max(seen, key=lambda r: r["per"])
    return {"id": r["id"], "name": r["name"], "why": f"Nobody on this list is growing fast this week, but clips of {r['name']} get the most views for the size of the audience."}


# ------------------------------------------------------------------ the person's own clips
def account(text):
    """A name out of whatever was typed: @name, name or a link to the page."""
    text = str(text).strip()
    found = re.search(r"(?:youtube\.com|tiktok\.com)/@([\w.\-]{2,40})", text) or re.fullmatch(r"@?([\w.\-]{2,40})", text)
    if text and not found:
        raise ValueError("Type the account name as it is after the @, or paste the link to the page.")
    return found[1] if found else ""


def read_page(site, name):
    cmd = [core.PYTHON, "-m", "yt_dlp", "--ignore-config", "--flat-playlist", "--playlist-end", "150", "--socket-timeout", "20", "-J", "--", PAGES[site].format(name)]
    try:
        r = core.run(cmd, timeout=120)
        data = json.loads(r.stdout) if r.stdout.strip() else {}
    except (subprocess.TimeoutExpired, ValueError):
        data = {}
    if not data or data.get("entries") is None:
        raise ValueError(f"{'YouTube' if site == 'youtube' else 'TikTok'} didn't show the videos of @{name}. Check the name, or try again later.")
    link = "https://www.youtube.com/shorts/{}" if site == "youtube" else "https://www.tiktok.com/@" + name + "/video/{}"
    return [{"site": site, "title": str(e.get("title") or "")[:200], "views": int(e["view_count"]), "url": link.format(e["id"]), "time": e.get("timestamp") or 0}
            for e in data["entries"] if e and e.get("view_count") is not None and re.fullmatch(r"[\w\-]{5,30}", str(e.get("id", "")))]


def known_posts():
    """Texts and streamers of clips made with this app, to recognise them on the pages."""
    names, out = core.read_json(post.STREAMERS, {}) or {}, []
    for clip in core.CLIPS.rglob("*.mp4"):
        saved = (core.read_json(post.file_of(clip, "saved"), {}) or {}).get("texts", {})
        note = clip.with_suffix(".txt")
        first = note.read_text(encoding="utf-8").split("\n")[0] if note.exists() else ""
        who = names.get(clip.parent.name, "")
        if who:
            out += [(plain(t), who) for t in (saved.get("title"), saved.get("caption"), first) if t and len(plain(t)) > 7]
    return out, sorted({n for n in names.values() if n}, key=len, reverse=True)


def plain(text):
    return re.sub(r"[^\w ]", "", re.sub(r"#\w+", "", str(text)).lower()).strip()


def streamer_of(title, posts, names):
    squeezed = re.sub(r"\W", "", title.lower())
    for n in names:
        if len(n) > 2 and re.sub(r"\W", "", n.lower()) in squeezed:
            return n
    p = plain(title)
    best = max(posts, key=lambda x: difflib.SequenceMatcher(None, p, x[0]).ratio(), default=None) if len(p) > 7 else None
    return best[1] if best and difflib.SequenceMatcher(None, p, best[0]).ratio() > 0.8 else ""


def refresh(accounts):
    """Read the pages again and remember the totals, so growth can be shown."""
    if not READING.acquire(blocking=False):
        raise ValueError("Your pages are already being read.")
    try:
        return read_all(accounts)
    finally:
        READING.release()


def read_all(accounts):
    old = core.read_json(FILE, {}) or {}
    wanted = {site: name for site, name in accounts.items() if name}
    if not wanted:
        raise ValueError("Add your YouTube or TikTok name first.")
    problems, videos = [], []
    for site, name in wanted.items():
        try:
            videos += read_page(site, name)
        except ValueError as e:
            problems.append(str(e))
            if old.get("accounts", {}).get(site) == name:      # keep showing what was known
                videos += [v for v in old.get("videos", []) if v["site"] == site]
    if len(problems) == len(wanted):
        raise ValueError(" ".join(problems))
    same, now = old.get("accounts", wanted) == wanted, time.time()
    today, total = datetime.now().strftime("%Y-%m-%d"), sum(v["views"] for v in videos)
    days = old.get("days", {}) if same else {}
    moments = [m for m in old.get("moments", []) if now - m[0] < 48 * 3600] if same else []      # for the line of today
    start = old.get("start", {}) if same else {}
    if start.get("day") != today:                        # what every video had when the day began, for "today"
        start = {"day": today, "views": {v["url"]: v["views"] for v in (old.get("videos") if same and old.get("videos") else videos)}}
    # a page that couldn't be read when the day began isn't full of new videos
    known = {"youtube" if "youtube.com" in url else "tiktok" for url in start["views"]}
    start["views"].update({v["url"]: v["views"] for v in videos if v["site"] not in known})
    if not problems:
        days[today] = total
        if len(moments) < 2 or total != moments[-1][1] or now - moments[-1][0] >= 600:
            moments.append([round(now), total])
    core.write_json(FILE, {"accounts": wanted, "videos": videos, "days": dict(sorted(days.items())[-400:]), "moments": moments[-1500:], "start": start, "read": now})
    return {**mine(), "problem": " ".join(problems)}


def mine():
    data = core.read_json(FILE, {}) or {}
    videos, (posts, names) = data.get("videos", []), known_posts()
    groups, start = {}, data.get("start", {}).get("views", {}) if data.get("start", {}).get("day") == datetime.now().strftime("%Y-%m-%d") else None
    for v in videos:
        v["today"] = max(v["views"] - start.get(v["url"], 0), 0) if start is not None else 0      # a new video starts at 0
        v["streamer"] = streamer_of(v["title"], posts, names)
        if v["streamer"]:
            groups.setdefault(v["streamer"], []).append(v["views"])
    return {"videos": sorted(videos, key=lambda v: -v["views"])[:60], "count": len(videos), "total": sum(v["views"] for v in videos),
            "typical": round(statistics.median(v["views"] for v in videos)) if videos else 0, "read": data.get("read", 0), "problem": "",
            "today": sum(v["today"] for v in videos), "moments": data.get("moments", []),
            "days": [[d, n] for d, n in data.get("days", {}).items()],
            "by": sorted(({"name": n, "typical": round(statistics.median(x)), "count": len(x)} for n, x in groups.items()), key=lambda g: -g["typical"])[:10]}
