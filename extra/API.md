# Clipwich API

A small web service on your own computer. Send it a YouTube, Twitch or Instagram link, or a video file on this PC,
and it gives back finished vertical clips. Other programs, scripts, bots and automations can use it.

Start it with `Start API.bat` in the `extra` folder. The window shows the address and your key. Leave the window open.

    Address  http://127.0.0.1:8765
    API key  mc_xxxxxxxx…

The key is also in `%LocalAppData%\MyClipper\api_key.txt`. Send it with every request except `/v1/health`:

    Authorization: Bearer mc_xxxxxxxx…        (or the header  X-API-Key: mc_xxxxxxxx…)

Make a new key (the old one stops working): `"Start API.bat" --new-key`. Another port: `"Start API.bat" --port 8766`.

## Quick start

PowerShell:

    $h = @{ Authorization = "Bearer mc_YOUR_KEY" }
    $job = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8765/v1/jobs -Headers $h -ContentType "application/json" `
           -Body (@{ url = "https://www.twitch.tv/videos/123456789"; look_for = "Funny"; count = 5 } | ConvertTo-Json)
    Invoke-RestMethod -Uri "http://127.0.0.1:8765/v1/jobs/$($job.id)" -Headers $h

Python: run `python example.py <link or file>`. It starts a job, waits, and saves the clips into a folder.

## How a job goes

`POST /v1/jobs` returns at once with a job id. Ask `GET /v1/jobs/{id}` until `status` is `done`.

| status | meaning |
|---|---|
| queued | waiting for its turn (one clipping job runs at a time) |
| downloading | fetching the link |
| analyzing | listening to the video and choosing moments |
| ready | moments found; you asked for `"export": false` and can now export the ones you want |
| exporting | making the clip files |
| done | finished; `clips` lists the files |
| failed | `error` says why. `clips` may still hold the ones that worked |
| cancelled | stopped by you |

`stage` is `download`, `analyze` or `export`, and `pct` is the progress of that stage. While downloading, `download` also
shows `speed_bytes_per_second`, `seconds_left`, `downloaded_bytes` and `total_bytes`.

## Endpoints

| | |
|---|---|
| `GET /v1/health` | no key needed. Shows the version and whether it is busy |
| `POST /v1/jobs` | start a job |
| `GET /v1/jobs` | your latest jobs (`?limit=50`, up to 200) |
| `GET /v1/jobs/{id}` | one job with its moments and clips |
| `POST /v1/jobs/{id}/export` | export moments you choose, with your own trims and styles |
| `DELETE /v1/jobs/{id}` | stop a running job, or remove a finished one from the list (files stay) |
| `GET /v1/jobs/{id}/clips/{n}/video` | the clip file (supports Range). `/thumbnail` is a cover picture, `/text` the title and hashtags |

## Starting a job: `POST /v1/jobs`

Send **one** of `url` or `file`. Everything else is optional.

| field | what it does |
|---|---|
| `url` | one YouTube, Twitch or Instagram link |
| `file` | a full path to a video on this PC, written with forward slashes: `"C:/Videos/stream.mp4"` |
| `from`, `to` | with `url` only. Fetch just that part of a long stream: `"from": "1:20:00", "to": "1:45:00"` |
| `export` | `true` (default) makes the clips at once. `false` stops after finding moments |
| `min_score` | 0–100. Only export moments scoring at least this |
| `look_for` | `Everything` (default), `Funny`, `Angry`, `Emotional`, `Exciting`, `Hot takes`, `Useful` |
| `custom` | describe it yourself, up to 300 characters: `"when he loses the boss fight"`. Overrides `look_for` |
| `length` | clip length in seconds, like `"30-60"` (default), `"15-30"`, `"60-90"` |
| `count` | 0 (default) means every good moment, or 1–40 for the best ones |
| `shape` | `9:16` (default), `1:1`, `16:9` |
| `layout` | `follow` (default, follows the face), `facecam` (face cam on top), `blur` (blurred background) |
| `facecam` | `[x, y, width, height]` as fractions from 0 to 1, for the `facecam` layout |
| `captions` | `highlight` (default), `plain`, `box`, `none` |
| `color` | highlight color: `yellow`, `green`, `cyan`, `pink`, `orange` |
| `position` | caption position: `low`, `middle`, `high` |
| `hook` | `true` (default) shows a short title on screen at the start |
| `quality` | download quality: `720`, `1080`, `1440`, `best` |
| `whisper` | speech model: `large-v3-turbo` (best), `medium`, `small` (fastest) |
| `model` | the Ollama model that picks moments, like `qwen3:14b` |

Your own choices from the app's Settings (download sign-in, speech model, AI model, quality) are the defaults. The look of the
clips (shape, captions and so on) always starts from the defaults above, not from what you last used in the window.

Unknown fields are refused, so a typo like `"captons"` gives an error instead of being ignored.

## Choosing moments yourself

    POST /v1/jobs            { "file": "C:/Videos/stream.mp4", "export": false }
    GET  /v1/jobs/{id}       → status "ready", "moments": [ { "index": 0, "start": 13.0, "end": 45.7, "type": "funny",
                                  "title": "…", "hook": "…", "reason": "…", "score": 91, "text": "what is said" }, … ]
    POST /v1/jobs/{id}/export
         { "moments": [0, { "index": 2, "start": 118.5, "end": 150, "title": "My own title" }],
           "shape": "1:1", "captions": "box" }

`moments` is a list of moment numbers. Use an object to trim a moment or change its title or on-screen text. Leave `moments`
out to export all of them (or only those at `min_score` or above). The export request can also change `shape`, `layout`, `facecam`,
`captions`, `color`, `position` and `hook`.

## Results

Each item in `clips` has `index` (which moment it came from), `title`, `start`, `end`, `type`, `size` (bytes),
`path` (where the file is on this PC), and the addresses for `video`, `thumbnail` and `post_text`.
Files are kept in `Videos\My Clipper\Clips`, in a folder named after the source video.

## Errors

Failures return JSON like `{ "error": { "code": "invalid_field", "message": "\"shape\" must be one of: 9:16, 1:1, 16:9." } }`.

| status | code | meaning |
|---|---|---|
| 400 | `invalid_field`, `unknown_field`, `invalid_url`, `invalid_json`, `source_required`, `file_not_found` | fix the request |
| 401 | `unauthorized` | missing or wrong key |
| 403 | `bad_host` | reach the API at `127.0.0.1` or `localhost` |
| 404 | `not_found` | no such job, clip or address |
| 409 | `busy`, `nothing_to_export` | the job is still working, or has no moments |
| 413 | `too_large` | request bigger than 64 KB |

## Good to know

- **One clipping job at a time.** The rest wait in `queued`, because they all use the graphics card. Downloads can run in parallel.
- **Security.** By default only this computer can reach it, and every request needs the key. `"Start API.bat" --host 0.0.0.0` opens it to
  your network: anyone there who has the key can use it, and the connection is not encrypted, so keep the key private.
  A `file` job can read any video on the PC the API runs on, so don't share the key with people you wouldn't give that access.
- **Restarting.** Finished jobs stay in the list. A job that was running when the API stopped is marked `failed`; start it again.
- **No callbacks.** There are no webhooks, so poll the job every few seconds.
- **Downloads.** Only download and post videos you have the right to use. Instagram often needs you signed in: sign in with
  Firefox, then choose Firefox under Settings in the app.
