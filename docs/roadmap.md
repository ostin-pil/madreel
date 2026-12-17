# Roadmap

What sessions build next, in order. A session takes the top item it can
finish, says which it took and why in its log, deletes the item when it is
done, and appends at the end any work it found. Only the owner moves an
item up. A new idea that changes what madreel is goes to
`docs/decisions.md` first, and its item is added when the owner rules.

**An item** is a heading `## Q-<session>.<k>. <What, in one sentence>`,
numbered by the session that filed it, then:

- `needs_user:` `yes` if it can't finish without the owner (a look, a real
  account, a pick), else `no`
- `ruling:` the decision that allows it
- `done_when:` what can be checked: a test that passes, a file that exists
- `after:` optional, the items that must be done first

## Q-4.3. Edit lists: segments from captures, with plugin edit steps

- needs_user: no
- ruling: D-012, D-013
- done_when: a cut made from two or more segments, with a crossfade and a punch-in, is recorded step by step in its sidecar; the Cut screen adds, reorders and trims segments

## Q-4.4. Import a video edited elsewhere as a version of a cut

- needs_user: no
- ruling: D-012
- after: Q-4.3
- done_when: `madreel import <mp4> --from <cut or capture>` writes a version with its sources and a journal event

## Q-1.1. Fix the Steam export's real column headers

- needs_user: yes (a real Steamworks UTM export)
- ruling: D-001
- done_when: a fixture of a real export's header row replaces the guessed one in `tests/test_track.py`

## Q-1.2. Upload to YouTube

- needs_user: yes (a consent with the upload scope)
- ruling: D-006
- done_when: a `youtube.upload` verb in `allow` uploads a cut and records it in the ledger in one step

## Q-1.3. Compare MJPEG and OGV captures

- needs_user: no
- ruling: D-003
- done_when: one run captured both ways and cut, with sizes and a look at frames, recorded in `research/`

## Q-1.4. A Claude Code plugin for the weekly loop

- needs_user: no
- ruling: D-001
- done_when: a skill drives capture, cut, post, track and report against a manifest

## Q-5.1. Read real YouTube comments once

- needs_user: yes (an API key, and a posted video that has comments)
- ruling: D-013, D-016
- done_when: `madreel track reactions` has read a real video's comments and replies, and the answer, with names removed, replaces the hand-built one in `tests/test_reactions.py`

## Q-5.2. A digest of what people said, kept when the comments go

- needs_user: yes (D-018 for YouTube, and who reads the comments: a Claude API key, or an agent session)
- ruling: D-017
- after: D-018 for YouTube comments; another source need not wait
- done_when: `madreel digest <record id>` writes one digest per video and read to a committed file, the trail shows it in place of comments that have gone, and the report can group hooks by it. A digest holds no comment text and no name, and nothing about who the commenters are (age, faith, politics, health and the like, which YouTube also forbids)

A digest holds, each with how many comments it rests on:

- sentiment, split by what it is about: the game, the video, the price or the wait
- references: what is named, whether it is actual (a game, film, person, place, event) or cultural (a meme, a catchphrase, a genre, an era), and whether the comparison is praise or a complaint
- intent: wishlisted, will buy, will not and why
- questions: platform, release date, price, language, how it plays
- requests and ideas
- complaints and bugs seen in the footage
- misreadings: what viewers took the game or the hook to be
- moments: which second or scene people name
- the hook: whether they repeat it, answer it or argue with it
- languages the comments are in
- how it was made: the dates covered, how many comments, and which model or person read them
