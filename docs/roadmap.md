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

## Q-4.1. Reactions from plugins, and YouTube comments as the first

- needs_user: no
- ruling: D-013
- done_when: a `madreel.reactions` entry point is found and run for each source the manifest lists; the YouTube comments source appends reactions linked to ledger records; tests cover a fake source and the YouTube reader on recorded responses

## Q-4.2. A Trail screen and `madreel trail <id>`

- needs_user: no
- ruling: D-014
- after: Q-4.1
- done_when: one cut or one video shows its build, capture, cut version, posts, numbers over time and reactions on one timeline, on the desk and in the terminal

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

## Q-2.1. See the desk's players play in a visible browser tab

- needs_user: yes (an automation tab was hidden in sessions 2 and 3, so Chrome deferred every video)
- ruling: D-009
- done_when: a cut and a capture's preview play and scrub on the desk
