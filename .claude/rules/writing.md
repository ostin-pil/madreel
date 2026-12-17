# Writing

Every document in this repository leads with its answer, in plain words.
That covers the README, the decision log, the roadmap, session logs, and
commit and PR bodies.

Two readers. The owner rules from an entry's first line. The next session
arrives knowing nothing this one knew, and needs to know where the evidence
is.

- **The answer first.** What is true, what was decided, or what is asked,
  in the first sentence. The reasoning follows it.
- **One finding to a sentence.** What broke, what still holds, what happens
  next, each said once.
- **Say how a claim was checked.** A run, a test, a page read. Otherwise
  mark it *asserted*.
- **Say what to do about it.** A finding with no consequence is a note,
  and it goes in a session log.
- **Plain words over this repository's jargon.** A term the owner did not
  use gets a few words of explanation the first time it appears.
- **No game's content, names or story.** The repository is public (D-001).

The prose gate (`.prose-mint.toml`) checks the structural tells in the
documents it scopes: em dashes, arrows, "not X but Y" and the like. Write
around them, don't suppress them.
