"""Quiet background music, only where it helps a clip. Every built-in track was written for this app, so nobody can claim it."""
import re, tempfile
from pathlib import Path
import core

MOODS = ("warm", "calm", "tense", "playful")
BUILT_IN, OWN = core.HERE / "music", core.VIDEOS / "Music"      # OWN: the person's tracks, in a folder per mood
SOUNDS = {".mp3", ".wav", ".m4a", ".ogg", ".flac", ".opus"}
LEVELS = {"quiet": -10, "normal": -5, "louder": 0}             # tracks are at -18 LUFS, speech at -14


def prepare():
    for mood in MOODS:
        (OWN / mood.capitalize()).mkdir(parents=True, exist_ok=True)


def tracks(mood):
    """The person's own tracks for a mood if there are any, otherwise the built-in ones."""
    folder = OWN / mood.capitalize()
    mine = sorted(p for p in folder.iterdir() if p.suffix.lower() in SOUNDS) if folder.is_dir() else []
    return mine or sorted(BUILT_IN.glob(f"{mood.capitalize()} - *"))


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


def choose(clip, s, video, words):
    """The track for a clip and why. A clip that is made again keeps what it had."""
    if "track" in clip:
        path = Path(clip["track"]) if clip["track"] else None
        if path and not path.is_file():                 # the app moved, or the file is gone
            path = BUILT_IN / path.name
        return path if path and path.is_file() else None, ""
    asked = clip.get("music") or "auto"
    if asked == "none" or (asked == "auto" and s.get("music", "fit") != "fit"):
        return None, ""
    mood = asked if asked in MOODS else mood_of(clip)
    if not mood or not (found := tracks(mood)):
        return None, ""
    begin, end = float(clip["start"]), float(clip["end"])
    if asked == "auto" and is_busy(video, begin, end, [w for w in words if begin <= w["start"] < end]):
        return None, "there is already a lot to hear"
    return found[int(begin) % len(found)], ""


def mix(level, length):
    """Lower while somebody talks, up again in the pauses, gone at the end."""
    fade = max(length - 1.5, 0)
    return (f"[0:a:0]loudnorm=I=-14:TP=-1.5,aresample=48000,aformat=channel_layouts=stereo,asplit[talk][key];"
            f"[1:a:0]aresample=48000,aformat=channel_layouts=stereo,volume={LEVELS.get(level, -5)}dB,afade=t=in:d=1.2,afade=t=out:st={fade}:d=1.5[bed];"
            f"[bed][key]sidechaincompress=threshold=0.05:ratio=3:attack=60:release=900:knee=4[low];"
            f"[talk][low]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.84:level=0:latency=1,afade=t=out:st={max(length - 0.3, 0)}:d=0.3[sound]")


RUDE = re.compile(r"\b(f+u+c+k\w*|f\*+\w*|motherf\w*|shit\w*|bullshit|bitch\w*|cunt\w*|dick\w*|pussy|asshole\w*|ass|bastard\w*|whore\w*|slut\w*|"
                  r"nigg\w*|fag\w*|retard\w*|rape\w*|kill (?:your|my)self|kys|suicide|nazi\w*|hitler|putain|merde|connard\w*|salope\w*|encul\w*)\b|f\*\*", re.I)


def weak(hook, text):
    """Why an opening text shouldn't be used as it is, or nothing."""
    plain = lambda t: " ".join(re.sub(r"[^\w ]", " ", t.lower().replace("'", "")).split())
    h = plain(hook)
    if not h:
        return "empty"
    if RUDE.search(hook):
        return "rude"
    if len(h.split()) >= 3 and f" {h} " in f" {plain(text)} ":
        return "only a quote"                           # quotes are where misheard words end up on screen
    return ""
