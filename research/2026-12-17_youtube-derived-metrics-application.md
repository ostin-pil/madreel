# Applying to YouTube for derived metrics: the answers, ready to paste

The owner sends this; madreel's sessions cannot. It asks YouTube to accept
madreel's Google Cloud project for the "Analytics & Reporting" use case, which
is what allows a digest of comments to be made and kept (D-018). Without it,
`youtube-comments` stays off for digests.

Send it at https://support.google.com/youtube/contact/yt_api_form. Its fields
were read by session 5 on 2026-12-17, except its last section (Section 6),
which the fetch did not reach. Fields marked **[owner]** hold details that
must not go in this public repository: fill them in on the form itself.

Before sending, three things must exist, because the form asks for their
addresses and pictures: `PRIVACY.md` and `TERMS.md` merged into `main`, and the
screenshots listed under Evidence.

## Section 1: Request type

"Complete a compliance audit to request for additional quota". The form has no
choice for derived metrics alone; the quota asked for below is "No change", and
the derived metrics agreement is in Section 5.

## Section 2: Organization and contact

- Applying as: an individual user
- Full legal name, legal address, contact name and email: **[owner]**
- Organization's legal name: self
- Primary website: https://github.com/ostin-pil/madreel
- Category: Creator Tools and Services
- Organization size: Independent Developer/Sole Proprietor

## Section 3: Business model

**Describe your organization's work as it relates to YouTube** (100 to 5,000
characters):

> madreel is a free, open-source command-line tool and local web page for small
> game developers. It cuts short videos from a game's own footage, keeps a
> ledger of where each video was posted, and reads back how each did, so a
> developer can tell which opening idea brings people to the game's store
> page. For YouTube it reads the developer's own channel's statistics through
> the Data and Analytics APIs with read-only OAuth consent, and the public
> comments on the developer's own videos with an API key.
>
> We ask to be accepted for derived metrics so that a developer can keep a
> digest of what viewers said about each video after the comments themselves
> are deleted at 30 days. A digest counts comments by sentiment (about the
> game, the video, the price or the wait), lists things viewers compared the
> game to, their questions, requests and complaints, and whether they repeat
> or argue with the video's opening line. It holds no comment text, no names
> and nothing about who the commenters are. It is kept at most 36 months,
> outside version control, and is labelled everywhere it is shown as the
> tool's own reading and not YouTube's figures. madreel also shows wishlists
> per 1,000 views, its own ratio of Steam wishlists to YouTube views, labelled
> the same way.
>
> Everything runs on the developer's own computer with their own Google Cloud
> project. madreel has no server and collects nothing. Its value to YouTube's
> ecosystem is that a small developer learns which of their videos viewers
> respond to, and makes more of those.
>
> Three questions we would be glad to have answered: whether a digest of
> themes and named references, besides sentiment counts, falls within the
> derived metrics allowance; whether comment text may be read by a language
> model the developer runs under their own account to write the digest; and
> whether the wishlists per 1,000 views ratio needs this allowance.

- Target audience: Individual Content Creators; Software Developers
- Monetization: Free service (we do not charge users)
- Google or YouTube representative: No Google representative
- How you learned of the API: Google Developer Documentation
- Content Owner ID, Google Ads Customer ID: leave empty

## Section 4: The API client

- API client name: madreel (it does not contain "YouTube")
- Primary access URL: https://github.com/ostin-pil/madreel
- Privacy policy URL: https://github.com/ostin-pil/madreel/blob/main/PRIVACY.md
- Terms of service URL: https://github.com/ostin-pil/madreel/blob/main/TERMS.md
- Publicly accessible: Yes (anyone can install it; it has no sign-in of its own)
- Demo account: none. madreel has no accounts. Say so in Section 6, and point
  to the README's install steps.

## Section 5: Use case and quota

- Project numbers: 1
- Google Cloud project number: **[owner]** (the project holding madreel's
  OAuth client and API key)
- Use case categories: Analytics & Reporting; Tools for Creators
- Users sign in with a Google account (OAuth 2.0): Yes
- Derived metrics: tick both acknowledgements
- Expected API usage: fewer than 1,000 requests per day
- Endpoints: `youtube.videos.list`, `youtube.commentThreads.list`,
  `youtube.comments.list` (and the YouTube Analytics API's `reports.query`, if
  the list has it)
- Quota: No change / Default quota

## Evidence

| the form asks for | what to give |
|---|---|
| Privacy policy screenshots | `PRIVACY.md` on GitHub, from its top to its storage table |
| Homepage screenshot | the README on GitHub, showing its link to the privacy policy |
| Terms of service | `TERMS.md` on GitHub, as a screenshot or printed to PDF |
| OAuth flow screenshots | **[owner]** Google's consent page as *Connect YouTube* opens it, with the two read-only scopes, and madreel listed at https://myaccount.google.com/permissions, where it is removed |
| Dashboard screenshots | the desk's Trail screen with a labelled digest, and its Report screen with the labelled ratio. Session 5 made both from a test repository holding no real game. |

## After it is sent

- Record the date sent, and YouTube's answer when it comes, in D-018.
- If accepted, set `accepted_for_derived_metrics: true` under
  `youtube-comments` in each game's manifest that should be digested.
- If refused, YouTube comments stay undigested, and D-018 says why.
