# madreel

Cut marketing video from game builds, vertical and horizontal, and track which
videos bring wishlists.

A small game's short-video marketing is a numbers game: three to five posts a
week for two months, each testing one hook, judged on completion and tracked
wishlists rather than views. madreel makes the posting a script and an hour of
choosing. It records a scripted run from a Godot build, cuts it to both shapes
with captions, a seamless loop and an end card, keeps a ledger of every video
posted, reads back how each one did, and ranks the hooks by wishlists per view.

madreel runs on your computer and collects nothing. It uses YouTube API
Services: what it reads and keeps is in [PRIVACY.md](PRIVACY.md), and its
terms, which include YouTube's, are in [TERMS.md](TERMS.md).

madreel holds no game content. Each game repository that uses it carries a
manifest saying what madreel may do there, and everything madreel writes (the
captures, the cuts, the ledger, the metrics) stays in that repository.

## Status

v0.1. Capture, cut, ledger, YouTube and Steam tracking, reactions, the trail,
the report and the desk work and are tested, and capture and cut were run against a real Godot
4.8, from the command line and from the desk. Upload
is not built yet (see [Upload](#upload)), and neither is a TikTok adapter (see
[TikTok](#tiktok)).

## Install

```
uv tool install git+https://github.com/ostin-pil/madreel
```

The name `madreel` is free on PyPI and will be claimed by the first release.
madreel needs `ffmpeg` and `ffprobe` (with libass, which every common build
has), and Godot 4 for `capture`. It finds each one from an environment
variable first (`MADREEL_FFMPEG`, `MADREEL_FFPROBE`, `MADREEL_GODOT`), then
from a path saved on this machine by the desk's Setup screen, then from the
PATH, so no manifest has to name where a program is installed.

Then, inside a game repository that has a manifest:

```
madreel desk --open    # the whole loop in a browser, Setup first if anything is missing
madreel check          # or, in a terminal: the manifest, and where each program is
```

## The manifest

Every game repository holds one `.claude/madreel-manifest.md`. Copy
[examples/madreel-manifest.md](examples/madreel-manifest.md) and edit it. madreel
reads its fenced YAML block, and the prose around the block is for people.

The `allow` list says what madreel may do in that repository:

| verb | what it may do |
|---|---|
| `capture` | run Godot to record a scripted run into `paths.captures` |
| `cut` | write videos into `paths.cuts` |
| `ledger` | write `paths.ledger` |
| `track` | read YouTube and Steam data into `paths.metrics`, and reactions into `paths.reactions` |
| `report` | read the ledger, the metrics and the trail |

A verb left out is refused, with the manifest's path in the message. The
manifest is committed, often publicly, so madreel refuses one that holds a path
on someone's machine (a drive letter, `/Users/`, `/home/`, `~/`) or names the
Godot binary.

## Capture

```
madreel capture showcase
```

A run is a scene in the game that plays a scripted camera path and calls
`get_tree().quit()` when it is done. The manifest names it:

```yaml
runs:
  showcase:
    scene: res://capture/showcase.tscn
    seconds: 40                        # a cap, passed as --quit-after
    resolution: 1920x1080
    format: avi                        # or ogv, from Godot 4.5
    args: ["--capture-run=showcase"]   # read in the game with OS.get_cmdline_user_args()
```

madreel starts Godot with `--write-movie` and `--fixed-fps 30`, so every frame
renders at an exact time step whatever the machine's speed, and two takes of
the same run match. With `godot.export` set, it records from an exported build
instead of the editor binary.

Godot 4.8 ignores `--resolution` when it writes a movie and records at the
project's window size. madreel therefore sets the size the way Godot reads it:
an `override.cfg` beside project.godot (or the exported build) with the
`window_width_override` and `window_height_override` settings, removed when the
run ends. If the project already has an `override.cfg`, madreel refuses rather
than edit it. After the run it reads the movie back and warns if the size is
not the one asked for.

Each capture gets a sidecar JSON with the run, the scene, the game's commit and
whether its tree was dirty, and the movie's sha256. That commit follows the
video into the ledger.

## Cut

```
madreel cut marketing/captures/showcase-20261215-222232.avi \
    --name pov-01 --hook strangest-frame --format pov \
    --captions pov-01.txt --start 4 --length 22
```

One capture in, two videos out:

| shape | size | for |
|---|---|---|
| `vertical` | 1080x1920 | TikTok, Instagram Reels, YouTube Shorts |
| `horizontal` | 1920x1080 | YouTube videos, the Steam trailer |

`--shape vertical` or `--shape horizontal` makes one. Both are H.264 and AAC at
30 fps, with the index at the front of the file, which is what every platform
above accepts.

**Captions** come from a text file and are burned in with libass. An `.srt` file
works, and so does madreel's plain format, one caption a line with times from
the start of the cut:

```
# start  end   text
0        2.5   POV: you have five minutes
2.5      6     to take the television back
0:06     0:09  which version?\nA or B
```

On a vertical cut the captions sit in the upper third, clear of the platform's
own caption, buttons and progress bar. On a horizontal one they sit along the
bottom. A caption that starts after the cut ends is left out with a warning.

**The loop.** A vertical cut's last half second fades into its own first frame,
so a viewer who watches twice sees no seam. The cut plays the window from 0.5 s
to its end and cross-fades the tail into the window's first 0.5 s, so it comes
out half a second shorter than the window. The game's sound gets the same
cross-fade. `--no-loop` turns it off, `--loop` turns it on for a horizontal
cut, and `cut.loop_seconds` sets the length.

**The end card** covers the last 3 seconds: the manifest's `end_card.text`
("Wishlist on Steam" unless changed) in large type, or `end_card.image`, a PNG
drawn over the centre. `--no-card` leaves it off.

**Sound.** The game's own sound by default, silence if the capture has none, or
`--sound jingle.wav --sound-name "the jingle"` to put a track under it (it is
trimmed to the cut and faded at both ends). The ledger records which.

**Framing.** `--fit crop` (the default) fills the frame and cuts the sides;
`--focus 0.3` takes the crop from left of centre. `--fit blur` shows the whole
picture over a blurred, filled copy of itself.

Each cut gets a sidecar JSON: the window, the hook, the captions with their
times, the end card, the sound, the framing, the capture's hash, the game's
commit, and when, from where and by which madreel it was made.

**Versions.** Cutting again under a name makes the next version, and the last
one moves with its sidecar to `<cuts>/.history/<name>/v<n>/`. Nothing is
overwritten, so a ledger record, which names the version and the hash it
posted, always points at a file that exists. A new version replaces the
current files only once every shape of it has been made, so a failed or
cancelled re-cut leaves the cut before it as it was.

## Journal and history

Everything madreel does in a game repository adds one line to
`paths.journal` (`marketing/journal.jsonl` by default): a capture, a cut
version, a post, a read of numbers, a read of reactions, and a desk job that
failed or was cancelled. Each line says when, which madreel, whether the command line or
the desk did it, and the hashes that tie it to what it was made from. The
file is append-only JSON lines, so `jq` reads it as well as the desk does.

The desk's **History** screen lists it newest first, filtered by kind, cut,
hook, platform, run, build, dates or text, with the filters kept in the
address. Captures, cuts, posts and numbers from before the journal existed are
found from their sidecars and records and marked "found". Each cut also has a
**Versions** screen that compares any two versions side by side, marking every
setting that differs, with both versions' players.

## Trail

```
madreel trail pov-01               # a cut: every version, everywhere it went
madreel trail pov-01-tiktok        # one posted video, and the version it posted
madreel trail pov-01 --json
```

The trail puts one cut or one video on one timeline, oldest first: the game's
commit, the capture, the cut versions, the posts, each read of the numbers with
what changed since the read before, and what people said, a day at a time.

```
2026-12-12 09:02  build 37b2b12643aa
                    the lamp flickers
2026-12-12 10:15  captured showcase-20261212-101502.avi
2026-12-12 11:40  cut pov-01 v1 (vertical, horizontal)
2026-12-13        posted pov-01-tiktok to tiktok
2026-12-15 09:00  numbers for pov-01-tiktok from manual
                    views 1,200, average viewed % 64
2026-12-17 09:00  numbers for pov-01-tiktok from manual
                    views 1,850 (+650), likes 40
```

Nothing is stored for it. Every step is read from the sidecars, the journal,
the ledger, the metrics and the reactions, so a video posted before the trail
existed has one. A step whose file is not on this machine is still shown, from
the ledger record. When a cut and a record share a name, `--as cut` or
`--as video` says which. The desk's **Trail** screen shows the same steps.

## Ledger

```
madreel ledger add --cut marketing/cuts/pov-01-vertical.mp4 \
    --platform tiktok --url https://www.tiktok.com/@account/video/7412345678901234567
madreel ledger list
madreel link pov-01-tiktok
```

A record is one video posted: its hook, format, shape, platform, sound, date,
the build it came from and its URL. The facts about the video are copied from
the cut's sidecar, and the cut is refused if its file has changed since madreel
made it. The shape must suit the platform: a horizontal cut cannot go to TikTok,
and a vertical one cannot be the Steam trailer. Machine paths stay out, since
the ledger is committed.

Platforms are `tiktok`, `youtube-shorts`, `instagram`, `youtube`, `steam` and
`other`. A YouTube URL must carry a video id, which `track youtube` needs.

Every record has a `utm_content`, its id unless `--utm-content` says otherwise,
and `ledger add` prints the Steam link to put under the video:

```
https://store.steampowered.com/app/480/?utm_source=tiktok&utm_medium=video&utm_campaign=clips&utm_content=pov-01-tiktok
```

That is how a wishlist finds its way back to a video. A link shared by several
videos, such as the one in a TikTok bio, gets one `utm_content` for all of them,
and the report keeps those wishlists apart (see [Report](#report)).

## Track

Every run appends snapshots to `paths.metrics`, so the file is a history. The
report reads the newest value of each number for each video and source, so an
entry that carries only today's views keeps the wishlists typed last week.

### YouTube

madreel reads with your own Google Cloud project. Make an OAuth client of type
*Desktop app*, enable the YouTube Data API v3 and the YouTube Analytics API, then:

```
madreel secret set youtube-client-id
madreel secret set youtube-client-secret
madreel track youtube --auth      # once: Google's consent page, read-only scopes
madreel track youtube             # every time after
```

`--auth` listens once on 127.0.0.1 for Google's answer (the loopback flow, with
PKCE) and keeps only the refresh token. The scopes are `youtube.readonly` and
`yt-analytics.readonly`.

For each YouTube record a run reads live views, likes and comments from the
Data API, then from the Analytics API the views, engaged views, average view
duration and average percentage viewed since the posting date, and the
retention curve (`audienceWatchRatio` and `relativeRetentionPerformance` over
`elapsedVideoTimeRatio`, one query a video, because the API takes one video per
retention query). Analytics lags by 48 to 72 hours, so a video posted yesterday
shows live views and no watch figures yet.

While the consent screen is in *Testing*, Google expires refresh tokens after
seven days. madreel says so when it happens; run `--auth` again, or publish the
consent screen.

### Steam

Steam has no API for UTM analytics. Download the table from Steamworks
(Marketing, UTM Analytics) as `.csv` and read it in:

```
madreel track steam utm-export.csv --from 2026-12-01 --to 2026-12-15
```

Steam counts wishlists made within 72 hours of a click and finalises them four
days after the visit, so export a range that ended at least four days ago.
Export the whole period each time: the newest import for each `utm_content`
replaces the older ones. Steam does not document the export's columns, so madreel
finds them by name (one mentioning `utm_content`, one `wishlist`, one `visit`,
preferring Steam's trusted visits) and lists the headers when it cannot.

### TikTok

TikTok's Display API gives a video's views, likes, comments and shares, with no
watch time or completion. Those come only from its Business API, for business
and creator accounts, and a business account loses trending sounds. The
Research API is closed to commercial use. So v0.1 has no TikTok adapter, and
TikTok's numbers are typed in from the app's own analytics:

```
madreel track manual pov-01-tiktok --views 18400 --avg-percent 71 --shares 32
```

`track manual` works for any record and any platform. The details and sources
are in [research/2026-12-15_platform-apis.md](research/2026-12-15_platform-apis.md).

### Reactions

```
madreel secret set youtube-api-key     # once
madreel track reactions
```

A reaction is something a person said about a posted video. Each source of them
is a plugin, and the manifest turns it on by name:

```yaml
reactions:
  youtube-comments:
    max_threads: 500      # per video, newest first
```

`youtube-comments` comes with madreel. It reads the public comments and replies
on every YouTube record, with an API key from the same Google Cloud project.
The consent above cannot read comments, and the only one that can also lets its
holder post and delete, so madreel asks for a key instead. Restrict the key to
the YouTube Data API v3 when you make it. A call costs 1 of the project's
10,000 units a day and returns up to 100 threads.

**Comments stay off the record.** YouTube lets a tool keep them for 30 days
unless it reads them again, and git keeps everything for ever. So they go to
`paths.reactions`, a folder madreel gives its own `.gitignore`. Every read
replaces what was there, so a comment its author deleted goes too, and one not
read again for 30 days is deleted the next time madreel opens the file. The
author's name is never written. Each reaction links to the comment, where the
person can be answered.

**Writing a source.** A package registers an object under the
`madreel.reactions` entry point:

```toml
[project.entry-points."madreel.reactions"]
forum = "my_package:source"
```

The object has `wants(record)`, `read(record, settings)` and `keep_days`. The
fields of a reaction and what a read may raise are described at the top of
`madreel/reactions.py`. Installed beside madreel
(`uv tool install git+https://github.com/ostin-pil/madreel --with my-package`) and named in a manifest, it is
read with the rest. Installing it alone runs nothing.

### Digests

```
madreel digest brief pov-01-tiktok > brief.md
madreel digest add pov-01-tiktok digest.json
madreel digest show pov-01-tiktok
```

Comments go after 30 days. A digest is what stays: how many comments were
positive, mixed or negative about the game, the video, the price and the wait;
what people compared the game to, actual (a game, film, person, place, event)
or cultural (a meme, a catchphrase, a genre, an era), and whether as praise or
a complaint; whether they wishlisted it, and why not; their questions,
requests, complaints and misreadings; the moments they named; and whether they
repeated, answered or argued with the hook. Each item counts the comments it
rests on.

madreel writes no digest itself and runs no model. `digest brief` prints the
rules, the shape and the kept comments, and a person or a Claude Code session
reads it and writes the JSON. `digest add` refuses a digest that repeats eight
words in a row from any comment, counts more comments than were read, or has a
field the shape does not, so there is no place for who the commenters are. The
video's own channel's replies are left out of every count.

A digest is madreel's own reading, labelled so wherever it appears: in the
trail, on the desk and in `digest show`. It is kept in
`paths.reactions/digests/`, out of git, for as long as its sources allow.
YouTube allows a digest of its comments only to a project it has accepted for
derived metrics, so `youtube-comments` refuses until the manifest says so:

```yaml
reactions:
  youtube-comments:
    accepted_for_derived_metrics: true    # only once YouTube has said yes
```

A digest of YouTube comments is then kept 36 months at most. The application
is drafted in
[research/2026-12-17_youtube-derived-metrics-application.md](research/2026-12-17_youtube-derived-metrics-application.md).

## Report

```
madreel report                  # hooks, ranked by wishlists per view
madreel report --by format      # or sound, platform, shape
madreel report --json
```

```
#    hook                         videos      views  wishlists  wl/1k views    avg %
------------------------------------------------------------------------------------
1    pov-repossess                     1      20000         60         3.00     70.0
2    strangest-frame                   2      60000         42         0.70     85.0
3    unexplained-mechanic              2      10000          -            -        -
4    before-after                      1          0          -            -        -  (thin: under 1000 views)

Wishlists from links several videos share, not given to any hook:
  bio: 25 wishlists, from v4, v5
```

Views come from YouTube or from typed-in numbers, whichever is newer. Wishlists
come from the Steam export through each video's `utm_content`. When several
videos share a link, madreel cannot say which video earned a wishlist, so those
wishlists get their own line and are never split among the videos. Steam rows
whose `utm_content` is in no record are listed too. A group under 1,000 views is
marked thin, because a ratio from a few hundred views is mostly noise. The
average percentage viewed is weighted by views. Wishlists per 1,000 views is
madreel's own figure, and the report says so under the table.

## Desk

```
madreel desk                    # http://127.0.0.1:8766/
madreel desk --open --theme marketing/desk-theme.css --port 8770
```

A local page over one game repository that runs the whole loop, from capture
to report. Run it inside the game's repository; it needs `report` in the
manifest's `allow` list.

- **Setup.** Shown first while a program the manifest needs is missing.
  Where ffmpeg, ffprobe and Godot were found and how (the environment
  variable, a path saved on this machine, or the PATH), a field to save
  Godot's path after asking it for its version, the allow list, and the
  credentials, set or unset. The YouTube client id, secret and API key can be
  pasted here; they go to the credential store and are never shown again.
  *Connect YouTube* runs Google's consent in a new tab.
- **Capture.** The manifest's runs as cards with a Capture button, and the
  captures they made with their build, size and length. A capture also gets a
  small H.264 preview, because browsers play neither Godot's AVI nor its OGV.
- **Cut.** A capture in a player, with *Mark in* and *Mark out* for the
  window; hook, format, sound, loop and end card in a form; captions in a
  table, saved as `<name>.txt` beside the cut; and one frame of the framing
  (shape, crop or blur, focus) taken from the capture before the cut runs.
- **Cuts.** Every cut, newest first, both shapes side by side in looping
  players, with its hook, format, sound, captions, end card and the build it
  came from, and where it has been posted.
- **Record as posted.** From a cut's player, a form for the platform (only the
  ones that take that shape), the URL, the date and the rest. It writes the
  ledger record and shows the Steam link to put under the video, with a copy
  button.
- **Ledger.** Every posted video with its newest views, average percentage
  viewed and wishlists, filtered by hook, format, platform, sound, date or
  text. *Refresh YouTube* reads YouTube in the background, *Read reactions*
  reads the manifest's reaction sources, and a Steam UTM
  export dropped on the page is read in, with a copy kept under
  `marketing/steam/` beside the metrics.
- **One video.** Its numbers, views over time, YouTube's retention curve, its
  tracked link, and a form to type numbers in from TikTok's or any other
  platform's own analytics.
- **Report.** The ranking, by hook or any other grouping, with the same thin
  marks, shared links and unmatched rows as `madreel report`.
- **History** and each cut's **Versions**, described under
  [Journal and history](#journal-and-history).
- **Trail.** One cut or one video from its build to what people said about it,
  with a chart of its views, described under [Trail](#trail).

Every write goes through the same functions the command line calls, and each
checks its own verb in `allow`: capturing needs `capture`, cutting `cut`,
recording `ledger`, numbers and Connect `track`. A capture or a cut runs in
the background, one at a time, in a strip under the header that shows its
progress (Godot's frames counted in the AVI as it grows, ffmpeg's own progress
for a cut), the tail of its log and a Cancel button. Cancel stops the program
and everything it started, and deletes the half-written file. The page can
name only what the manifest names: a run by its name, a capture by its file
in `paths.captures`, a sound inside the repository.

Godot's saved path lives in madreel's config file for this machine
(`%APPDATA%\madreel\config.json` on Windows,
`~/Library/Application Support/madreel/` on macOS, `~/.config/madreel/`
elsewhere),
never in the repository. `MADREEL_GODOT` still wins when it is set, and Setup
says which of the two is in use.

The server answers only on 127.0.0.1, every write must carry the token the page
was served with, and a request naming another host is refused, so a page open
in another tab cannot write to it. Videos stream with range requests, and only
cuts in `paths.cuts` and the previews of captures are served. The page loads nothing
from the internet. Its look is a set of `--desk-*` CSS properties (colours and
fonts), and `--theme` serves a CSS file that sets them, so a game can dress the
desk in its own design without madreel knowing the game.

## Upload

Not built in v0.1, and checked before it was planned. YouTube changed its rule
on 2 November 2026: uploads through `videos.insert` from a project that has not
passed YouTube's audit are no longer forced to private, and an audit is now
needed only for more quota. Uploads have their own quota of 100 a day per
project. TikTok's Content Posting API still keeps an unaudited client's posts
private, so TikTok stays a manual post. A YouTube upload verb is the next step
for `madreel`, and it will need the `youtube.upload` scope, which the read-only
consent above does not grant.

## Secrets

```
madreel secret set <name>        # from stdin, or a hidden prompt
madreel secret list              # the names madreel uses, and where each resolves from
madreel secret get <name>
madreel secret rm <name>
madreel secret doctor            # what is holding the credentials
```

Values live in the operating system's credential store through `keyring`
(Credential Manager, Keychain, Secret Service), under the service `madreel`.
The environment wins over the store, so CI and SSH sessions need no vault:
`MADREEL_SECRET_YOUTUBE_CLIENT_ID` stands in for `youtube-client-id`, and
`MADREEL_SECRET_BACKEND=env` keeps every lookup to the environment. Error
messages are scrubbed of any value madreel knows.

## Development

```
uv run --with pytest --with pyyaml --with . python -m pytest tests -q
```

The cut tests run ffmpeg for real on synthetic captures and are skipped where
ffmpeg is missing; CI installs it on Linux and fails if they skip there. Nothing
in the suite reaches a network, a credential store or Godot. One test scans
every tracked file for paths on someone's machine and for credential-shaped
strings, and for any word listed in `.git/info/public-deny`, a file that lives
inside `.git` so it is never committed.

Sessions are logged in [sessions/](sessions/INDEX.md).

## Licence

MIT.
