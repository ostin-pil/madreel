# What the platforms let a tool read and post, December 2026

Checked by session 1 before `track` was built and before `upload` was planned.
Each claim says how it was checked. *Read* means the official page was opened
(through a fetch that returns a summary with short quotes, not the raw page).
*Snippet* means a search result or a third party, and is weaker.

## YouTube

**Uploads from an unaudited API project are no longer locked to private.** The
belief going in was the July 2020 rule: a project that has not passed YouTube's
compliance audit uploads only private videos. The Data API's revision history
reverses it in its entry of 2 November 2026: videos uploaded through
`videos.insert` from unverified projects "are no longer restricted" to private
viewing, and an upload with no `status.privacyStatus` defaults to public, unless
the channel's own settings default to private. The audits guide now says an
audit is needed only for more quota. *Read:*
https://developers.google.com/youtube/v3/revision_history and
https://developers.google.com/youtube/v3/guides/quota_and_compliance_audits.
The audit and quota form is https://support.google.com/youtube/contact/yt_api_form.

**Quota.** `videos.insert` has its own bucket since 1 June 2026: 100 uploads a
day and 100 a minute per project, one unit each. `videos.list` costs 1 unit from
the 10,000 a day shared by every other method. *Read:*
https://developers.google.com/youtube/v3/docs/videos/insert and
https://developers.google.com/youtube/v3/determine_quota_cost.

**View counting changed twice this year.** A public view counts the moment a
video starts (27 August 2026), and co-viewers count (16 November 2026). Views
from before and after those dates do not compare cleanly. *Read:* the revision
history above.

**Analytics.** `reports.query` takes `ids`, `startDate`, `endDate` and
`metrics`, and optionally `dimensions` and `filters`. Per video: `views`,
`engagedViews`, `averageViewDuration`, `averageViewPercentage`. Retention:
dimension `elapsedVideoTimeRatio` with `audienceWatchRatio` and
`relativeRetentionPerformance`, and the `video` filter takes one id, so it is
one query per video. `engagedViews` keeps the counting used before Shorts began
counting every start and replay on 31 March 2025, which makes it the fairer
number to compare a Short with a long video. Data lags 48 to 72 hours. Scopes:
`yt-analytics.readonly` plus `youtube.readonly`. *Read:*
https://developers.google.com/youtube/analytics/reference/reports/query,
https://developers.google.com/youtube/analytics/channel_reports,
https://developers.google.com/youtube/analytics/metrics,
https://developers.google.com/youtube/analytics/data_model.

**Comments** (added by session 5, 2026-12-17). `commentThreads.list` returns a
video's public comments for an API key alone. Through OAuth it takes only
`youtube.force-ssl`, which can also write, so the read-only consent madreel
asks for does not reach it. A thread carries at most 5 of its replies, and
`comments.list` with `parentId` gives the rest. Both cost 1 unit a call. *Read:*
the API's discovery document (revision 20261216),
https://developers.google.com/youtube/v3/docs/commentThreads/list,
https://developers.google.com/youtube/v3/docs/commentThreads and
https://developers.google.com/youtube/v3/determine_quota_cost.

**How long data may be kept.** Data read without a user's consent, comments
included: 30 calendar days, then delete it or read it again (III.E.4.d).
Statistics read with consent, which is what `paths.metrics` holds, may be kept
longer, while the tool checks every 30 days that the consent still stands
(III.E.4.b). Running `track youtube` at least monthly does that. *Read:*
https://developers.google.com/youtube/terms/developer-policies.

**Deriving anything from YouTube's data** is forbidden (III.E.4.h) except to
audited developers accepted for an analytics use case (III.L, from 1 June
2026). For them, sentiment read from comments is named as allowed and may be
kept 36 months, comment text still goes after 30 days, and viewers may not be
profiled by protected attributes. Neither page says whether comment text may be
sent to a language model's provider. *Read:* the page above and
https://developers.google.com/youtube/terms/derived-metrics-policy.

Not confirmed: which reports accept the `creatorContentType` dimension
(`SHORTS`, `VIDEO_ON_DEMAND`, ...). madreel does not use it; the ledger already
knows which records are Shorts.

## TikTok

**What a tool can read.** The Display API (`/v2/video/list/`,
`/v2/video/query/`, scope `video.list`) gives a video's `view_count`,
`like_count`, `comment_count` and `share_count`, for any account that
authorises the app. It has no watch time, completion or retention field.
*Read:* https://developers.tiktok.com/doc/tiktok-api-v2-video-object.

**Watch time and completion** appear only in the Business API's organic
reporting (`business/video/list`: `average_time_watched`,
`full_video_watched_rate`), for Business or Creator accounts. *Snippet only:*
TikTok's own field reference would not open in a fetch, and the field names
come from a third party's documentation. Treat as unverified.

**The Research API is closed to this use.** It is for academic researchers
working without commercial interest. *Read:*
https://developers.tiktok.com/products/research-api/.

**Posting.** The Content Posting API keeps an unaudited client's posts private
(`SELF_ONLY`), to at most five accounts a day, and those accounts must be
private. *Read:* https://developers.tiktok.com/doc/content-sharing-guidelines.

**So, for madreel.** The marketing research recommends a personal account,
because a business account loses trending sounds. That leaves the Display
API's four counts, with watch time and completion typed in from the app's own
analytics. v0.1 builds neither TikTok adapter: `madreel track manual` covers
every number, and a Display API adapter would save typing four of them. It is
the next TikTok step if the typing gets tedious.

## Steam UTM analytics

Steamworks counts visits (total, trusted, and tracked when the visitor was
logged in) and the wishlists, purchases and activations made within 72 hours
of a click through a link carrying `utm_source`, `utm_medium`, `utm_campaign`,
`utm_content` or `utm_term`. A link needs `utm_source` or `utm_campaign`.
Visits update hourly; conversions are final four days after the visit;
combinations with too few visits are hidden. The table downloads as `.csv`,
and there is no API. *Read:*
https://partner.steamgames.com/doc/marketing/utm_analytics.

The CSV's column headers are not documented anywhere that was found, so
`track steam` finds its columns by name and lists the headers when it cannot.
The first real export settles them.

## Godot's movie maker

`--write-movie <file>` with `--fixed-fps 30`, in the editor binary or an
exported build. AVI (MJPEG with PCM sound) in every Godot 4; OGV (Theora and
Vorbis) from 4.5; a PNG sequence with a `.wav`. A run ends with
`get_tree().quit()`, `--quit-after <frames>`, or an AnimationPlayer's "Movie
Quit On Finish". *Read:*
https://docs.godotengine.org/en/stable/tutorials/animation/creating_movies.html.

**Found by running it, not in the docs:** Godot 4.8 records at the project's
window size and ignores `--resolution` when writing a movie (800x600,
1280x720 and 1920x1080 all came out 1152x648, the default). Setting
`display/window/size/window_width_override` and `window_height_override` in
an `override.cfg` beside project.godot does change it, to sizes larger than
the screen too (1920x1080 on a 1707x1067 desktop, and 1080x1920).
