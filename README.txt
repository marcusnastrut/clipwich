CLIPWICH 9

Start
  1. Unzip into a new folder.
  2. Double-click setup.bat once. It installs or updates everything.
  3. Open Clipwich from your desktop, or with app.bat.

New in 9.1
  A thumbnail for every clip: the streamer cut out, big words, bright colors. Change it with the Thumbnail button.
  It is saved next to the clip. The first one downloads a model for cutting out people (176 MB, once).

New in 9.0
  Music: choose the track, volume, where it plays and where the song starts. Works before export and on finished clips.
  Redo captions puts the new clip in the place of the old one. No copies are kept.
  Settings shows what takes up space, and deletes old copies, leftovers and streams.
  Titles, descriptions and hashtags without swearing. A bigger AI at Groq can write them, with your own free key.
  Analysis updates by itself: viewers every 20 seconds, clip views every 5 minutes, your own views about every 3 minutes.
  More movement in the window. Turn it off in Settings.

New in 8.3
  Quiet background music where it fits. Every built-in track was written for Clipwich, so your clips can't be claimed for it.
  Choose the mood per clip, or switch it off. Put your own tracks in Videos\My Clipper\Music (only music you may use).
  Opening texts are written in clear words, without swearing or misheard quotes.

New in 8.2
  When several people talk, each gets their own captions, with their own place and color, also when they talk at once.
  The first export fetches two small models for this (35 MB).

New in 8.1
  New look, with a menu on the side and a sandwich that builds up while Clipwich works.
  Analysis tab: which streamers are worth clipping now, and how your own Shorts and TikToks do.

New in 8.0
  New name: My Clipper is now Clipwich. Your clips, settings and models stay where they are.
  Trending tab: the biggest live streamers on Twitch and their most watched clips. "Clip this" fetches
  that moment and makes it in your style. Needs your own free Twitch key, kept in twitch_key.json.

New in 7.8
  Post button on every clip in the Library. The AI suggests titles, a description and hashtags for
  YouTube Shorts and TikTok, opens the upload page and shows the file. You press Publish yourself.
  Clips you posted are marked, and you can show only the ones that are left.

New in 7.7
  Faster. Face tracking does less work, and a recheck loads the speech model once for many clips
  and skips clips that were already right. The log ends with how long each step took.

New in 7.6
  AI face tracking. It recognises the streamer and follows the face cam when it moves, changes size
  or disappears. Faces of game characters are ignored. Turn it off under Face cam if you like.

New in 7.5
  Library has a "Recheck all captions" button for clips you already made. Wrong ones are made again.
  If the stream was deleted, only the needed seconds are fetched again from the site.
  Old versions are kept in Videos\My Clipper\Replaced clips.
  The version is shown in the window and in Settings.

New in 7.4
  Optional Groq backup for captions, in Settings. Each person adds their own free key.
  The key is kept in %LocalAppData%\MyClipper\groq_key.txt. Never share that file.

New in 7.3
  Captions check themselves. Where speech recognition got stuck or skipped talking, the app
  listens again with a second model, then a third. Parts that stay unclear are listed for you.

New in 7.2
  Captions no longer get stuck repeating one phrase, and never stack on top of each other.
  "Fix misheard words" corrects names and words in captions, for example Chad = chat.
  The opening text stays off the face, and clips start at the beginning of a sentence.
  Videos you already searched are listened to once more. Press find again for new moments.

License
  PolyForm Shield 1.0.0. Free to use, also for your own channels. Not for sale or as a paid service. See LICENSE.txt.

Optional: make a setup.exe to share
  You don't need this for yourself.
  Double-click build-installer.bat once. It installs the free Inno Setup tool, then makes
  dist\Clipwich-Setup.exe. Share that file. It installs Clipwich and everything it needs.

API for scripts and other programs
  Double-click api.bat, then read API.md. python example.py <link or file> shows it working.

Your name and a donation link
  Open about.json in Notepad. Put your donation page in "donate" (it must start with https://).
  The Support button appears in the app once a link is there. Leave it empty to hide it.

Where things are
  Downloads and clips   Videos\My Clipper
  Models and settings   %LocalAppData%\MyClipper   (shared by later versions)
  Log                   %LocalAppData%\MyClipper\clipper.log

If the window does not open, run debug.bat and send the text it shows.
Only download and post videos you have the right to use.
