# Changelog

## 9.1

- A thumbnail for every clip: the streamer cut out, big words, bright colors.
- Change it with the Thumbnail button.
- It is saved next to the clip.
- The first one downloads a model for cutting out people (176 MB, once).

## 9.0

- Music: choose the track, volume, where it plays and where the song starts.
- Works before export and on finished clips.
- Redo captions puts the new clip in the place of the old one.
- No copies are kept.
- Settings shows what takes up space, and deletes old copies, leftovers and streams.
- Titles, descriptions and hashtags without swearing.
- A bigger AI at Groq can write them, with your own free key.
- Analysis updates by itself: viewers every 20 seconds, clip views every 5 minutes, your own views about every 3 minutes.
- More movement in the window.
- Turn it off in Settings.
- The installed folder has three parts now: app, runtime (Python) and extra.

## 8.3

- Quiet background music where it fits.
- Every built-in track was written for Clipwich, so your clips can't be claimed for it.
- Choose the mood per clip, or switch it off.
- Put your own tracks in Videos\My Clipper\Music (only music you may use).
- Opening texts are written in clear words, without swearing or misheard quotes.

## 8.2

- When several people talk, each gets their own captions, with their own place and color, also when they talk at once.
- The first export fetches two small models for this (35 MB).

## 8.1

- New look, with a menu on the side and a sandwich that builds up while Clipwich works.
- Analysis tab: which streamers are worth clipping now, and how your own Shorts and TikToks do.

## 8.0

- New name: My Clipper is now Clipwich.
- Your clips, settings and models stay where they are.
- Trending tab: the biggest live streamers on Twitch and their most watched clips.
- "Clip this" fetches that moment and makes it in your style.
- Needs your own free Twitch key, kept in twitch_key.json.

## 7.8

- Post button on every clip in the Library.
- The AI suggests titles, a description and hashtags for YouTube Shorts and TikTok, opens the upload page and shows the file.
- You press Publish yourself.
- Clips you posted are marked, and you can show only the ones that are left.

## 7.7

- Faster.
- Face tracking does less work, and a recheck loads the speech model once for many clips and skips clips that were already right.
- The log ends with how long each step took.

## 7.6

- AI face tracking.
- It recognises the streamer and follows the face cam when it moves, changes size or disappears.
- Faces of game characters are ignored.
- Turn it off under Face cam if you like.

## 7.5

Released together with 7.6.

- Library has a "Recheck all captions" button for clips you already made.
- Wrong ones are made again.
- If the stream was deleted, only the needed seconds are fetched again from the site.
- Old versions are kept in Videos\My Clipper\Replaced clips.
- The version is shown in the bottom right corner and in Settings.

## 7.4

- Optional Groq backup for captions, in Settings.
- Each person adds their own free key.
- The key is kept in %LocalAppData%\MyClipper\groq_key.txt.
- Never share that file.

## 7.3

- Captions check themselves.
- Where speech recognition got stuck or skipped talking, the app listens again with a second model, then a third.
- Parts that stay unclear are listed for you.

## 7.2

- Captions no longer get stuck repeating one phrase, and never stack on top of each other.
- "Fix misheard words" corrects names and words in captions, for example Chad = chat.
- The opening text stays off the face, and clips start at the beginning of a sentence.
- Videos you already searched are listened to once more.
- Press find again for new moments.

## 7.1

- First public version, as My Clipper.
