# Decisions

What constrains madreel, why, and who ruled it. This is the manifest's
`issues_file`, so `/session-start` lists the OPEN and PROPOSED entries.

**How entries are written.**

- **Filing is not ruling.** A session files the questions it raises here as
  OPEN entries, in the session that raises them, so the next session sees
  them. Rulings are the owner's. A session may record a ruling the owner gave
  in conversation, and says so.
- **An entry that states a cost, a capability or a limit says how it was
  checked**: the test, the run or the page read. Otherwise it is marked
  *asserted* or *inherited*, so the next session knows it is cheap to
  overturn.
- **An OPEN or PROPOSED entry starts with an "In short" line** that says
  what is asked now, in plain words. Ruled, the line stays as *As filed*.
- **Numbers never move.** A new entry takes the next number. One that is
  overturned stays where it is, marked with the entry that replaced it.
- **Nothing here names a game.** The repository is public, and a game's
  content, names and story belong to its own repository.

## DECIDED

**D-001. madreel is its own public repository and holds no game content.**
Owner, session 1 (2026-12-15). A game repository carries
`.claude/madreel-manifest.md`, whose `allow` list says which verbs madreel
may use there, and everything madreel writes stays in that repository. The
reason: one tool serves several games, and the decision to use it belongs to
each game. Modelled on klin.

**D-002. The manifest names no path on anyone's machine.** Session 1,
amended by session 3. A manifest is committed, often publicly. madreel
refuses one holding a drive letter, `/Users/`, `/home/` or `~/`, and finds
each program from its environment variable, then a path saved on this machine
(D-010), then the PATH. Checked by `tests/test_manifest.py` and
`tests/test_public.py`.

**D-003. A capture's size goes in through a temporary `override.cfg`.**
Session 1. Godot 4.8 ignores `--resolution` when it writes a movie: checked
against a real Godot 4.8, where 800x600, 1280x720 and 1920x1080 all recorded
1152x648, the project default. `window_width_override` and
`window_height_override` in an `override.cfg` set it. madreel writes that
file for the length of a capture, removes it in every case, and refuses a
project that already has one.

**D-004. TikTok's numbers are typed in.** Session 1. TikTok's Display API
gives four counts and no watch time. Watch time needs a business or creator
account, and a business account loses trending sounds. Read on TikTok's
developer pages, `research/2026-12-15_platform-apis.md`. `track manual`
covers TikTok and anything else.

**D-005. Wishlists from a shared link are never split among its videos.**
Session 1. A `utm_content` that several videos carry (a bio link) is
reported on its own line, because any split would be invented.

**D-006. Upload is not in v0.1.** The brief for session 1. YouTube's 2020
rule locking an unaudited project's uploads to private was reversed on
2 November 2026 (read in the Data API's revision history), so upload is no
longer blocked. It waits on the roadmap.

**D-007. The desk can do nothing the command line cannot.** Session 2.
Every write after a cut goes through `madreel/actions.py`, which the command
line calls too, and each checks its own verb in `allow`. Session 3 kept this
for captures and cuts: a job runs the same `capture.capture` and `cut.cut`.

**D-008. The desk reviews and records, and starts no cut.** Session 2, the
plan's default when its question went unanswered. **Replaced by D-009.**

**D-009. The desk runs the whole loop.** Owner, session 3 (2026-12-16), on
reading a plan after a trial run took eight terminal steps. Setup, Capture
and Cut screens, one background job at a time with progress and Cancel.

**D-010. Godot's path is saved per machine, and `MADREEL_GODOT` wins.**
Owner, session 3. The desk's Setup screen saves it in madreel's config file
for this machine, never in a repository, after asking the program for its
version. The environment variable overrides it, and the screen says which is
in use.

**D-011. The YouTube client id and secret can be typed on the desk.**
Owner, session 3. They go straight to the operating system's credential
store and are never shown again. `madreel secret set` keeps working.

**D-012. Basic editing is built inside madreel, for now.** Owner,
2026-12-17, recorded by session 4. A cut becomes a short edit list of
segments, stored with the cut so its history covers every edit. Anything
beyond that is made in a real editor and brought back through an import that
records the video's sources. Whether editing later moves to its own tool
stays open: the edit steps are plugins (D-013), so they can move.

**D-013. Reaction sources and edit steps are plugins.** Owner, 2026-12-17,
recorded by session 4. Each is found through a Python entry point
(`madreel.reactions`, `madreel.edits`), so a new one can live in its own
package and a manifest turns it on per repository. The only reaction source
built first is YouTube comments.

**D-014. Every cut is a version, and its history is browsable in the
desk.** Owner, 2026-12-17, recorded by session 4. Cutting again under a
name makes the next version and never overwrites the last, because a ledger
record names the exact file it posted. Where older versions are kept did not
matter to the owner, so session 4 keeps them under
`<cuts>/.history/<name>/v<n>/`. The desk's History screen lists everything
madreel did, newest first, filterable, from an append-only journal.

**D-016. Comments are read with an API key, and madreel never asks for a
consent that can write.** Session 5. Reading comments through OAuth takes the
`youtube.force-ssl` scope, which also posts and deletes, while public comments
need only an API key. Checked in Google's published API description (revision
20261216) and on the `commentThreads.list` page. The key travels in a header,
so it is in no address: a call with a wrong key came back "API key not valid",
which shows the header is read. Comments held for review stay unread.

**D-017. Comments are not kept; what they say is.** Owner, 2026-12-17, ruling
on session 5's question. Comments stay in a folder git ignores, without names,
and one not read again for 30 days is deleted, as session 5 built it: YouTube
lets a tool keep data read without consent no longer than that (III.E.4.d). The
exact words are not needed. What is kept for good is a digest of each video's
comments: the sentiment, and the references people made, actual or cultural.
The owner left the rest of the list to the session, and it is Q-5.2 on the
roadmap. No digest is made from YouTube comments until D-018 is ruled.

**D-018. madreel applies to YouTube for derived metrics, and a person or a
Claude Code session writes each digest.** Owner, 2026-12-17, ruling on session
5's question.

*As filed:* YouTube's developer policies say a client must not "access or use
API Data to create new or derived data or metrics" (III.E.4.h), except an
audited developer accepted for an analytics use case (III.L, from 1 June
2026). That exception names sentiment read from comments as allowed, keeps it
36 months, and still gives comment text 30 days; breaking it can cost quota or
API access. Read at the source on 2026-12-17.

The owner chose to apply, and session 5 drafted the answers
(`research/2026-12-17_youtube-derived-metrics-application.md`) and wrote the
privacy policy and terms the form asks for. Until YouTube accepts,
`youtube-comments` refuses to be digested; the manifest's
`accepted_for_derived_metrics: true` turns it on. The owner also chose who
reads the comments: for now a Claude Code session the owner starts, from
`madreel digest brief`, so madreel itself calls no model and holds no model
key. The application asks YouTube whether that is allowed, and whether a digest
of themes and references counts, and whether the report's wishlists per 1,000
views needs the allowance. Both of madreel's own figures are labelled as
madreel's wherever they are shown, which the allowance requires.

## OPEN

**D-015. One desk for several game repositories?**

*In short:* should one `madreel desk` serve several game repositories at
once, or stay one desk per repository?

Filed by session 2, whose plan asked it and got no answer, so its default
(one desk per repository) holds. Nothing built since depends on the answer.

## PROPOSED

None.

## REJECTED

None.
