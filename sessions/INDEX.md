# Session index: madreel

madreel's sessions are its own. Work here is never part of a consuming
project's session: the decision to build the tool belongs in the project that
asked for it, and how the tool got built is logged here.

| # | Date | Log | What happened |
|---|---|---|---|
| 1 | 2026-12-15 | [session 1](2026-12-15_session_1.md) | Repo birth. Capture through Godot's movie maker, a cut to both shapes with captions, a measured seamless loop and an end card, the ledger, YouTube and Steam tracking, and the report ranking hooks by wishlists per view. Against a real Godot 4.8, `--resolution` turned out to be ignored by the movie writer, so the size goes in through a temporary `override.cfg`. YouTube reversed its private-upload rule for unaudited projects on 2 November 2026; TikTok's APIs give no watch time to a personal account, so TikTok is typed in. 102 tests. |
| 2 | 2026-12-16 | [session 2](2026-12-16_session_2.md) | The desk: a local page over one game repository with five screens (cuts in looping players, record as posted, the ledger with Refresh YouTube and a dropped Steam CSV, one video's numbers and retention, the report), local-only with a per-run token, themed by `--desk-*` properties. Every write moved into `actions.py`, which the command line now calls too. Checking it in Chrome found `uv run --with .` serving a stale build, messages lost to a redraw, and a views-only entry blanking older numbers, all fixed. Video playback was not seen because the test tab was hidden. 117 tests. |
| 3 | 2026-12-16 | [session 3](2026-12-16_session_3.md) | The whole loop from the desk: Setup (programs, a per-machine Godot path, the YouTube client, Connect), Capture and Cut screens, and one background job at a time with live progress and Cancel. Godot prints nothing per frame while writing a movie, so its AVI is counted as it grows; Cancel kills the whole process tree, because a shim's child kept writing. Run in Chrome against a real Godot 4.8 and ffmpeg, including Cancel. Playback still unseen in a hidden tab. 145 tests. |
