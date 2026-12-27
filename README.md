# Clipwich

A free Windows app that turns long streams and videos into short, vertical clips for TikTok, YouTube Shorts and Instagram Reels. It runs on your own PC, without a subscription. It used to be called My Clipper.

## What it does

- **Find who to clip.** See the biggest live streamers on Twitch, their most watched clips, and whose clips are growing. Needs your own free Twitch key.
- **Download** YouTube, Shorts, Twitch and Instagram Reels links. For a long stream you can fetch just one part.
- **Find the best moments** with an AI on your PC: funny, angry, emotional, exciting, or anything you describe.
- **Make vertical clips** with word-by-word captions. Everybody who talks gets their own captions, and the face cam is followed when it moves.
- **Fix captions.** Clipwich checks its own captions, and can check finished clips again.
- **Add music.** Eight original CC0 tracks, or your own. Choose the volume, where it plays and where the song starts.
- **Make a thumbnail** for every clip: the streamer cut out, big words, bright colors.
- **Post** with suggested titles, descriptions and hashtags, without swearing. You press Publish yourself.
- **See how your clips do** on Shorts and TikTok, from your public pages. No password needed.
- **Local API** so scripts and other programs can send a link or file and get clips back. See [API.md](API.md).

## Install (Windows 10 or 11)

1. Download **Clipwich-9.1.zip** from the [Releases](../../releases) page and unzip it into a new folder.
2. Double-click `setup.bat` once. It installs Python, FFmpeg, Deno and Ollama with winget, and downloads the AI model (about 9 GB).
3. Open **Clipwich** from the desktop, or with `app.bat`.

A recent graphics card helps a lot with speech recognition and the AI model. If the window doesn't open, run `debug.bat` to see the error.

**Updating from My Clipper or an older Clipwich:** do the same in a new folder. Your clips, settings and downloaded models are found again.

### Optional: make a setup.exe

Double-click `build-installer.bat`. It installs the free Inno Setup tool and makes `dist\Clipwich-Setup.exe`. The installer isn't digitally signed, so Windows may say "unknown publisher".

## What leaves your PC

Your videos are never uploaded by Clipwich. It goes online to download streams, tools and models, and to read public Twitch, YouTube and TikTok pages. Two things are optional and only work with your own Groq key: a backup that sends the sound of short pieces with unclear speech, and a writer for titles that gets the words said in a clip, its working title and the streamer's name.

## Versions

See [CHANGELOG.md](CHANGELOG.md).

## Support

Clipwich is free and always will be. If it saves you time, you can support it on [Ko-fi](https://ko-fi.com/marcus18080). You never have to.

## License

Licensed under the PolyForm Shield License 1.0.0. You can use it for any purpose, including for your own channels, but you can't sell it or offer it as a paid service. See `LICENSE.txt`. The fonts have their own licence in `FONT-LICENSE.txt`, and the built-in music is CC0, see `music/MUSIC-LICENSE.txt`.

## Your responsibility

Only download and post videos you have the right to use. Credit the creators.
