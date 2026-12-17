# Privacy

madreel runs on your own computer and sends nothing to the people who make
it. It has no server, no account and no analytics of its own. This page says
what it reads, where it keeps it, for how long, and how to remove it.

madreel uses YouTube API Services. Google's privacy policy covers what Google
does with your data: https://policies.google.com/privacy. By using madreel's
YouTube features you also agree to the YouTube Terms of Service (see
[TERMS.md](TERMS.md)).

## What madreel reads, and from where

- **Your own channel's statistics**, through YouTube's Data and Analytics APIs,
  after you consent on Google's own page: views, likes, comment counts, watch
  time and retention for the videos you recorded in madreel's ledger. The
  consent asks only for read-only access (`youtube.readonly` and
  `yt-analytics.readonly`).
- **Public comments on your own videos**, through the YouTube Data API with an
  API key from your own Google Cloud project. Only comments anyone can see are
  read. madreel drops the commenter's name, channel and picture as it reads,
  so it never writes them anywhere.
- **Your Steam UTM export**, a file you download from Steamworks and give it.
- **Numbers you type in** from other platforms' own analytics.

## Where it keeps them, and for how long

Everything is kept in files inside the game repository you run madreel in,
and nowhere else.

| what | where | for how long |
|---|---|---|
| the videos you posted (the ledger) | `marketing/videos.jsonl` | until you delete it |
| statistics read from YouTube | `marketing/metrics.jsonl` | until you delete it; reading them again at least every 30 days keeps your consent checked, as YouTube requires |
| public comments | `marketing/reactions/`, which madreel keeps out of git | 30 days from the last time they were read. A comment its author deleted goes at the next read. |
| digests of comments (sentiment, references, questions; no comment text and no names) | `marketing/reactions/digests/`, kept out of git | at most 36 months, and only once YouTube has accepted the project for derived metrics |
| a record of what madreel did (the journal) | `marketing/journal.jsonl` | until you delete it; it never holds a comment |

Credentials (the OAuth client, its refresh token and the API key) are kept by
your operating system's credential store, never in a file madreel writes.

## Who else sees it

Nobody, unless you share the files. A repository you push to a public host
makes its committed files public; the comments and digests are kept out of git
so that they are not among them.

A digest is written by you or by a Claude Code session you start and ask to
write one. In that case the comments are sent to Anthropic under your own
account, as anything else you give that session is.

## How to remove it

- Stop madreel reading your channel: remove its access at
  https://myaccount.google.com/permissions, and run
  `madreel secret rm youtube-refresh-token`.
- Remove the API key: `madreel secret rm youtube-api-key`, and delete the key in
  your Google Cloud project.
- Delete the files above. madreel keeps no copy elsewhere.

## Contact

Questions about madreel's handling of data go to the issue tracker:
https://github.com/ostin-pil/madreel/issues.
