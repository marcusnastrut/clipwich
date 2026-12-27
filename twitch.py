"""What is popular on Twitch: who has the most viewers now, and which clips people watched most. Uses the person's own free key."""
import json, re, threading, time, urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import os
import core

API, LOGIN = os.getenv("CLIPPER_TWITCH", "https://api.twitch.tv/helix"), os.getenv("CLIPPER_TWITCH_LOGIN", "https://id.twitch.tv/oauth2/token")
CONSOLE = "https://dev.twitch.tv/console/apps/create"
KEY_FILE = core.DATA / "twitch_key.json"            # apart from the settings, so it never travels with jobs or logs
MADE = core.DATA / "trending_made.json"
PERIODS = {"day": 1, "week": 7, "month": 30}
LOCK, TOKEN, CACHE = threading.Lock(), {}, {}


def creds():
    data = core.read_json(KEY_FILE, {}) or {}
    return data.get("id", ""), data.get("secret", "")


def ready():
    return all(creds())


def fetch(request):
    try:
        with urllib.request.urlopen(request, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise Refused(e.code) from None
    except OSError:
        raise ValueError("Twitch couldn't be reached. Check your internet connection.") from None


class Refused(Exception):
    def __init__(self, code):
        self.code = code


def new_token(client, secret):
    body = urllib.parse.urlencode({"client_id": client, "client_secret": secret, "grant_type": "client_credentials"}).encode()
    try:
        data = fetch(urllib.request.Request(LOGIN, body, {"Content-Type": "application/x-www-form-urlencoded"}))
    except Refused:
        raise ValueError("Twitch didn't accept this key. Copy the Client ID and a new Client Secret from the Twitch console.") from None
    TOKEN.update(value=data["access_token"], until=time.time() + data.get("expires_in", 3600) - 120)


def save_key(client, secret):
    client, secret = client.strip(), secret.strip()
    if not client and not secret:
        KEY_FILE.unlink(missing_ok=True)
        TOKEN.clear(); CACHE.clear()
        return False
    if not re.fullmatch(r"[A-Za-z0-9]{10,60}", client) or not re.fullmatch(r"[A-Za-z0-9]{10,60}", secret):
        raise ValueError("Paste both the Client ID and the Client Secret. Each is one long word.")
    with LOCK:
        new_token(client, secret)
    core.write_json(KEY_FILE, {"id": client, "secret": secret})
    if not core.WINDOWS:
        KEY_FILE.chmod(0o600)
    CACHE.clear()
    return True


def get(path, fresh=60, **params):
    client, secret = creds()
    if not client:
        raise ValueError("Add your Twitch key first.")
    url = f"{API}/{path}?" + urllib.parse.urlencode({k: v for k, v in params.items() if v not in ("", None)}, doseq=True)
    if url in CACHE and time.time() - CACHE[url][0] < fresh:
        return CACHE[url][1]
    for again in (True, False):
        with LOCK:
            if TOKEN.get("until", 0) < time.time():
                new_token(client, secret)
            token = TOKEN["value"]
        try:
            data = fetch(urllib.request.Request(url, headers={"Client-Id": client, "Authorization": "Bearer " + token})).get("data", [])
            if len(CACHE) > 300:
                CACHE.clear()
            CACHE[url] = (time.time(), data)
            return data
        except Refused as e:
            if e.code == 401 and again:
                TOKEN.clear()
                continue
            if e.code == 429:
                raise ValueError("Twitch asks to slow down. Try again in a minute.") from None
            if e.code == 401:
                raise ValueError("Twitch no longer accepts your key. Add it again.") from None
            raise ValueError(f"Twitch answered with error {e.code}. Try again in a moment.") from None


def digits(text):
    return text if re.fullmatch(r"\d{1,20}", str(text or "")) else ""


def picture(url):
    return url if str(url).startswith("https://") else ""


def games():
    return [{"id": g["id"], "name": g["name"]} for g in get("games/top", first=40)]


def streamers(language="", game="", search=""):
    """The biggest live streams, or the channels matching a name."""
    if search.strip():
        found = [{"id": c["id"], "login": c["broadcaster_login"], "name": c["display_name"], "game": c.get("game_name", ""), "viewers": None,
                  "live": bool(c.get("is_live")), "face": picture(c.get("thumbnail_url"))} for c in get("search/channels", query=search.strip()[:60], first=12)]
        wanted = search.strip().lower()
        return sorted(found, key=lambda c: (c["login"] != wanted, not c["login"].startswith(wanted)))
    lang = language if re.fullmatch(r"[a-z]{2}", language or "") else ""
    live = get("streams", first=25, language=lang, game_id=digits(game))
    faces = {u["id"]: picture(u.get("profile_image_url")) for u in get("users", id=[s["user_id"] for s in live])} if live else {}
    return [{"id": s["user_id"], "login": s["user_login"], "name": s["user_name"], "game": s.get("game_name", ""), "viewers": s["viewer_count"],
             "live": True, "face": faces.get(s["user_id"], "")} for s in live]


def viewers(ids):
    """How many people watch these channels right now. Somebody who isn't in the answer has stopped streaming."""
    ids = [digits(i) for i in ids][:100]
    return {s["user_id"]: s["viewer_count"] for s in get("streams", fresh=15, user_id=[i for i in ids if i], first=100)} if any(ids) else {}


def clips(who, period="day", language=""):
    """The most watched clips of these channels, best first."""
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    span = {"started_at": (now - timedelta(days=PERIODS.get(period, 1))).isoformat().replace("+00:00", "Z"), "ended_at": now.isoformat().replace("+00:00", "Z")}
    who = [digits(w) for w in who if digits(w)][:15]
    if not who:
        return []
    with ThreadPoolExecutor(5) as pool:
        groups = list(pool.map(lambda w: get("clips", broadcaster_id=w, first=24 if len(who) == 1 else 8, **span), who))
    made, out = core.read_json(MADE, []) or [], []
    for c in (c for g in groups for c in g):
        offset = c.get("vod_offset")
        out.append({"id": c["id"], "url": c["url"], "title": c["title"], "name": c["broadcaster_name"], "views": c["view_count"], "seconds": float(c["duration"]),
                    "created": c["created_at"], "picture": picture(c.get("thumbnail_url")), "vod": digits(c.get("video_id")) if offset is not None else "",
                    "offset": int(offset or 0), "made": c["id"] in made})
    out.sort(key=lambda c: -c["views"])
    kept = []                                          # viewers often clip the same moment several times
    for c in out:
        if not any(c["vod"] and c["vod"] == k["vod"] and abs(c["offset"] - k["offset"]) < 20 for k in kept):
            kept.append(c)
    return kept[:36]


def clip_page(url):
    host = (urllib.parse.urlparse(str(url)).hostname or "").lower()
    if urllib.parse.urlparse(str(url)).scheme != "https" or not (host == "twitch.tv" or host.endswith(".twitch.tv")):
        raise ValueError("That isn't a Twitch link.")
    return url


def order(c):
    """How to fetch a clip: from the full stream with room around it, or the finished clip when the stream is gone."""
    page, seconds = clip_page(c["url"]), max(3.0, min(90.0, float(c["seconds"])))
    info = {"id": str(c["id"])[:120], "title": str(c["title"])[:100], "streamer": str(c["name"])[:60], "views": int(c["views"]), "length": seconds, "at": 0.0}
    if not digits(c.get("vod")):
        return page, None, info, None
    begin = max(0, int(c["offset"]) - 20)
    return "https://www.twitch.tv/videos/" + c["vod"], [begin, int(c["offset"]) + seconds + 20], {**info, "at": float(int(c["offset"]) - begin)}, page


def remember(id):
    made = core.read_json(MADE, []) or []
    if id not in made:
        core.write_json(MADE, (made + [id])[-3000:])
