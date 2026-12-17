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

## Q-5.3. Send the derived metrics application to YouTube

- needs_user: yes (the owner's legal details, the Google Cloud project number, and screenshots of Google's consent page)
- ruling: D-018
- after: PR #4 merged, so `PRIVACY.md` and `TERMS.md` have their addresses
- done_when: the form is sent, and the date sent and YouTube's answer are recorded in D-018

## Q-5.4. The first real digest

- needs_user: yes (YouTube's acceptance, or another reaction source with comments)
- ruling: D-017, D-018
- after: Q-5.1, Q-5.3
- done_when: a Claude Code session has written a digest from `madreel digest brief` for a real video, `digest add` kept it, and what the brief or the shape got wrong is fixed

## Q-5.5. Rank hooks by what people said

- needs_user: no
- ruling: D-017
- after: Q-5.4
- done_when: `madreel report --by` takes a digest's sentiment or intent, and the desk's Report screen shows it, labelled as madreel's own figure

## Q-5.6. Say when YouTube's numbers have not been read for 30 days

- needs_user: no
- ruling: D-016
- done_when: the desk and `madreel report` warn when a YouTube video's newest numbers are more than 30 days old, because YouTube expects a tool keeping them to check the consent every 30 days (III.E.4.b), and reading them again does that
