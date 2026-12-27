# My Clipper

A free app that turns long streams and videos into short, vertical clips for TikTok, YouTube Shorts and Instagram Reels. It runs on your own PC, with no subscription and no uploads to anyone's server.

## What it does

- **Download** YouTube, Shorts, Twitch and Instagram Reels links, with a progress bar and speed. For a long stream you can fetch just one part.
- **Find the best moments** with a local AI: funny, angry, emotional, exciting, hot takes, or anything you describe yourself.
- **Make vertical clips** (9:16, also square or wide) with word-by-word captions, a title at the start, and the speaker's face kept in frame. Put the streamer's face cam on top with the game below.
- **Review and edit** the moments it finds before you export.
- **Local API** so scripts and other programs can send a link or file and get finished clips back. See [API.md](API.md).

## Install (Windows 10 or 11)

1. Download **My-Clipper-Setup.exe** from the [Releases](../../releases) page and run it.
2. It installs Python, FFmpeg, Deno and Ollama with winget, and downloads the AI model (about 9 GB). You need an internet connection.
3. Open **My Clipper** from the desktop or Start menu.

Windows may say "unknown publisher", because the installer isn't digitally signed. Choose **More info**, then **Run anyway**.

A recent graphics card helps a lot with speech recognition and the AI model.

## Build the installer yourself

Download this repository, then double-click `build-installer.bat`. It installs the free Inno Setup tool and makes `dist\My-Clipper-Setup.exe`.

## Support

My Clipper is free and always will be. If it saves you time, you can support it on [Ko-fi](https://ko-fi.com/marcus18080). You never have to.

## License

Licensed under the PolyForm Shield License 1.0.0. You can use it for any purpose, including for your own channels, but you can't sell it or offer it as a paid service. See `LICENSE.txt`.

## Your responsibility

Only download and post videos you have the right to use. Credit the creators.
