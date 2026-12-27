"""Quiet background music. Every built-in track was written for this app, so nobody can claim it.

A clip with music keeps its own sound apart (a small file in SOUND), so the music can be changed later in seconds,
without making the picture again."""
import hashlib, json, math, os, re, tempfile
from pathlib import Path
import core

MOODS = ("warm", "calm", "tense", "playful")
BUILT_IN, OWN = core.HERE / "music", core.VIDEOS / "Music"      # OWN: the person's tracks, in a folder per mood
SOUND = core.DATA / "sound"
SOUNDS = {".mp3", ".wav", ".m4a", ".ogg", ".flac", ".opus"}


# ------------------------------------------------------------------ tracks
def prepare():
    for mood in MOODS:
        (OWN / mood.capitalize()).mkdir(parents=True, exist_ok=True)


def catalog():
    """All tracks: the person's own first. Clips remember the id, so it still works after an update."""
    out = []
    if OWN.is_dir():
        for p in sorted(OWN.rglob("*")):
            if p.suffix.lower() in SOUNDS and p.is_file():
                where = p.relative_to(OWN).parts
                mood = where[0].lower() if len(where) > 1 and where[0].lower() in MOODS else ""
                out.append({"id": "own:" + "/".join(where), "name": p.stem, "mood": mood, "own": True, "path": str(p)})
    for p in sorted(BUILT_IN.glob("* - *.ogg"), key=lambda p: (MOODS.index(p.stem.split(" - ")[0].lower()), p.stem)):
        mood, name = p.stem.split(" - ", 1)
        out.append({"id": "clipwich:" + name, "name": name, "mood": mood.lower(), "own": False, "path": str(p)})
    return out


def file_of(track):
    return next((Path(t["path"]) for t in catalog() if t["id"] == track), None)


def tracks(mood):
    """What fits a mood: the person's own tracks if there are any, otherwise the built-in ones."""
    fitting = [t for t in catalog() if t["mood"] == mood]
    return [t for t in fitting if t["own"]] or fitting


# ------------------------------------------------------------------ choosing
def clean(mix, length):
    """What the window sends, with every number inside its limits. None means no music."""
    if not isinstance(mix, dict) or not file_of(mix.get("track")):
        return None

    def number(key, usual, low, high):
        try:
            v = float(mix[key])
        except (KeyError, TypeError, ValueError):
            v = usual
        return round(min(max(v if math.isfinite(v) else usual, low), high), 2)
    begin = number("from", 0, 0, max(length - 1, 0))
    end = number("to", length, begin + 1, max(length, begin + 1))
    return {"track": mix["track"], "volume": number("volume", 50, 0, 100), "duck": bool(mix.get("duck", True)),
            "from": begin, "to": None if end >= length - 0.05 else end, "offset": number("offset", 0, 0, 3600)}


def mood_of(clip):
    """What fits by itself. Shouting, jokes and fast talk are better without music."""
    if clip.get("type") == "angry":
        return ""
    if "mood" in clip:
        return clip["mood"] if clip["mood"] in MOODS else ""
    return "warm" if clip.get("type") == "emotional" else ""


def is_busy(video, begin, end, words):
    """Is there already a lot to hear when nobody talks: loud game sound, or music on the stream?"""
    import numpy as np
    from recheck import samples, sound
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "a.wav"
        sound(video, wav, begin, end - begin)
        audio = samples(wav)
    n = 1600
    if len(audio) < n * 20:
        return False
    level = 20 * np.log10(np.sqrt((audio[:len(audio) // n * n].reshape(-1, n) ** 2).mean(1)) + 1e-6)
    talk = np.zeros(len(level), bool)
    for w in words:
        a, b = int((w["start"] - begin - 0.2) * 10), int((w["end"] - begin + 0.3) * 10)
        talk[max(a, 0):max(b, 0)] = True
    if talk.sum() < 10:
        return bool(np.median(level) > -30)
    speech = np.percentile(level[talk], 75)
    # without enough pauses, the quietest moments between the words say how loud the rest is
    rest = np.median(level[~talk]) if (~talk).sum() >= 15 else np.percentile(level, 8)
    return bool(speech - rest < 11)


def suggest(clip, s):
    """The mood and the track that a clip gets by itself, before anybody listens to it."""
    asked = clip.get("music") or "auto"                  # "music" is a wish for a mood, "mix" an exact choice
    if asked == "none" or (asked == "auto" and s.get("music", "fit") != "fit"):
        return None
    found = tracks(asked if asked in MOODS else mood_of(clip))
    return found[int(float(clip["start"])) % len(found)] if found else None


def choose(clip, s, video, words):
    """The music for a clip, and why there is none."""
    begin, end = float(clip["start"]), float(clip["end"])
    if "mix" in clip:                                    # chosen by the person, or kept from an earlier version of this clip
        return clean(clip["mix"], end - begin), ""
    track = suggest(clip, s)
    if not track:
        return None, ""
    if (clip.get("music") or "auto") == "auto" and is_busy(video, begin, end, [w for w in words if begin <= w["start"] < end]):
        return None, "there is already a lot to hear"
    return clean({"track": track["id"], "volume": s.get("music_volume", 50)}, end - begin), ""


# ------------------------------------------------------------------ mixing
def loudness_of(volume):
    """50 is a quiet bed under the voice, 100 is as loud as the voice. Below 1 there is nothing."""
    return -120 if volume < 1 else round(40 * math.log10(volume / 50) - 5, 2)


def graph(mix, length, ready=False):
    """ffmpeg's recipe: [0:a] is the clip, [1:a] the track. ready: this sound was already brought to its final volume."""
    begin, end = mix["from"], min(mix["to"] or length, length)
    long = max(end - begin, 0.5)
    voice = "" if ready else "loudnorm=I=-14:TP=-1.5,"
    fade_in, fade_out = min(1.2, long / 3), min(1.5, long / 3)
    parts = [f"[0:a:0]{voice}aresample=48000,aformat=channel_layouts=stereo,asplit=3[talk][key][alone]",
             f"[1:a:0]atrim=start={mix['offset']},asetpts=PTS-STARTPTS,aresample=48000,aformat=channel_layouts=stereo,atrim=duration={long},"
             f"volume={loudness_of(mix['volume'])}dB,afade=t=in:d={fade_in},afade=t=out:st={long - fade_out}:d={fade_out},adelay={int(begin * 1000)}:all=1[bed]"]
    if mix["duck"]:
        parts.append("[bed][key]sidechaincompress=threshold=0.05:ratio=3:attack=60:release=900:knee=4[low]")
    else:
        parts += ["[key]anullsink", "[bed]anull[low]"]
    parts.append(f"[talk][low]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.84:level=0:latency=1,afade=t=out:st={max(length - 0.3, 0)}:d=0.3[sound]")
    parts.append(f"[alone]afade=t=out:st={max(length - 0.3, 0)}:d=0.3[dry]")
    return ";".join(parts)


def arguments(mix):
    """The track as ffmpeg input, repeated as long as needed."""
    return ["-stream_loop", "-1", "-i", file_of(mix["track"]).resolve()]


# ------------------------------------------------------------------ remembering and changing
def id_of(clip):
    name = str(Path(clip).resolve().relative_to(core.CLIPS.resolve())).replace("\\", "/")
    return hashlib.md5(name.encode()).hexdigest()[:20]


def dry_of(clip):
    return SOUND / (id_of(clip) + ".m4a")


def store(clip, mix, dry=None):
    """Called after a clip was made: its music, and its own sound without it."""
    SOUND.mkdir(parents=True, exist_ok=True)
    note, kept = SOUND / (id_of(clip) + ".json"), dry_of(clip)
    if not mix:
        note.unlink(missing_ok=True)
        kept.unlink(missing_ok=True)
        return
    if dry:
        core.swap(dry, kept)
    core.write_json(note, mix)


def mix_of(clip):
    """The music a clip has now, or None."""
    if (mix := core.read_json(SOUND / (id_of(clip) + ".json"))):
        return mix
    import recheck
    old = (core.read_json(recheck.recipe_file(clip), {}) or {}).get("track")      # made by 8.3
    if not old:
        return None
    name = Path(old.replace("\\", "/")).name
    track = next((t for t in catalog() if Path(t["path"]).name == name), None)
    return {"track": track["id"], "volume": 50, "duck": True, "from": 0, "to": None, "offset": 0} if track else {"track": "", "volume": 0}


def name_of(clip):
    """What the Library shows, without searching for the file."""
    mix = core.read_json(SOUND / (id_of(clip) + ".json"))
    return mix["track"].split(":", 1)[1].rsplit("/", 1)[-1].rsplit(".", 1)[0] if mix else ""


def details(clip):
    """What the music window needs to know about a finished clip."""
    mix, dry = mix_of(clip), dry_of(clip)
    locked = bool(mix) and not dry.exists()
    return {"mix": mix, "dry": str(dry) if mix and not locked else "", "tracks": catalog(),
            "locked": "This clip was made before its music could be changed. Press Redo captions once, then you can change it here." if locked else ""}


def change(clip, mix):
    """New music under a finished clip. The picture is copied as it is, so this takes a second or two."""
    clip, had = Path(clip), mix_of(clip)
    length = float(json.loads(core.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", clip]).stdout)["format"]["duration"])
    mix = clean(mix, length)
    if not mix and not had:
        return
    dry = dry_of(clip)
    if had and not dry.exists():
        raise ValueError(details(clip)["locked"])
    SOUND.mkdir(parents=True, exist_ok=True)
    before = clip.stat()
    with tempfile.TemporaryDirectory() as tmp:
        own, out = Path(tmp) / "own.m4a", Path(tmp) / "new.mp4"
        if had:
            own = dry
        elif core.run(["ffmpeg", "-y", "-loglevel", "error", "-i", clip, "-vn", "-c:a", "copy", own]).returncode:
            raise ValueError("This clip has no sound to put music under.")
        if mix:
            cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", own, *arguments(mix), "-i", clip, "-filter_complex", graph(mix, length, ready=True),
                   "-map", "2:v:0", "-map", "[sound]", "-map_metadata", "-1", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", out,
                   "-map", "[dry]", "-f", "null", "-"]
        else:
            cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", own, "-i", clip, "-map", "1:v:0", "-map", "0:a:0", "-c", "copy", "-movflags", "+faststart", out]
        r = core.run(cmd)
        if r.returncode:
            raise ValueError("The music couldn't be changed: " + (" ".join(core.clean_lines(r.stderr))[-200:] or "ffmpeg stopped"))
        core.swap(out, clip)
        os.utime(clip, (before.st_atime, before.st_mtime))      # still the same clip: it keeps its place, its check and its post texts
        store(clip, mix, own if mix and not had else None)
