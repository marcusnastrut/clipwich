"""What takes up space on this computer, and getting it back. Nothing here is deleted without the person asking for it."""
import re, shutil, time
from pathlib import Path
import core, cover, engine, music, post, recheck

UNFINISHED = re.compile(r"\.(part|ytdl|temp|new)(-Frag\d+)?$|\.part-Frag\d+|\.dry\.m4a$|\.temp\.\w+$")


def size_of(paths):
    total = 0
    for p in paths:
        try:
            total += p.stat().st_size
        except OSError:
            pass
    return total


def files_in(folder):
    return [p for p in folder.rglob("*") if p.is_file()] if folder.is_dir() else []


def leftovers():
    """Files that belong to nothing any more: notes about deleted clips and streams, and pieces of downloads that were stopped."""
    clips = list(core.CLIPS.rglob("*.mp4"))
    known = {music.id_of(c) for c in clips}
    folders = {c.parent.name for c in clips}
    out = [p for folder in (music.SOUND, recheck.RECIPES) for p in files_in(folder) if p.name.split(".")[0] not in known]
    out += [p for p in files_in(cover.FOLDER) if p.parent.name not in known]
    for file in core.PROJECTS.glob("*.json"):
        data = core.read_json(file)
        if isinstance(data, dict) and data.get("video") and not Path(data["video"]).exists() and engine.safe(Path(data["video"]).stem) not in folders:
            out += list(core.PROJECTS.glob(file.stem + "*"))
    old = time.time() - 86400                             # younger ones may still be in use
    out += [p for folder in (core.DOWNLOADS, core.CLIPS) for p in files_in(folder) if UNFINISHED.search(p.name) and p.stat().st_mtime < old]
    return sorted(set(out))


def report():
    streams = sorted((p for p in files_in(core.DOWNLOADS) if p.suffix.lower() in (".mp4", ".mkv", ".webm", ".mov", ".m4v", ".ts")), key=lambda p: -p.stat().st_size)
    return {"free": shutil.disk_usage(core.VIDEOS).free, "clips": size_of(files_in(core.CLIPS)), "old": size_of(files_in(recheck.OLD)),
            "rest": size_of(leftovers()), "streams": [{"path": str(p), "name": p.stem, "size": p.stat().st_size} for p in streams]}


def clean():
    """The copies that older versions kept, and the leftovers."""
    gone = size_of(files_in(recheck.OLD))
    shutil.rmtree(recheck.OLD, ignore_errors=True)
    for p in leftovers():
        size = size_of([p])
        try:
            p.unlink()
            gone += size
        except OSError:
            pass                                          # in use: next time
    return gone


def remove(path):
    try:
        path.unlink(missing_ok=True)
    except PermissionError:
        raise ValueError("This file is open in another program. Close it and try again.") from None


def delete_clip(clip):
    clip = Path(clip)
    notes = [music.dry_of(clip), music.SOUND / (music.id_of(clip) + ".json"), recheck.recipe_file(clip), post.file_of(clip, "saved"), post.file_of(clip, "ideas")]
    remove(clip)
    cover.forget(clip)
    for p in (clip.with_suffix(".jpg"), clip.with_suffix(".txt"), *notes):
        p.unlink(missing_ok=True)
    if not any(clip.parent.iterdir()):
        clip.parent.rmdir()


def delete_stream(path):
    path = Path(path).resolve()
    if not path.is_relative_to(core.DOWNLOADS.resolve()) or not path.is_file():
        raise ValueError("That video isn't in your downloads any more.")
    remove(path)
