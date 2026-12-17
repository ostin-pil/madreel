# madreel manifest

Copy this file to `.claude/madreel-manifest.md` in a game repository and edit
the block. madreel reads the fenced YAML block and nothing else, so the prose
around it is for whoever opens the file next.

The block is committed with the game. Keep machine paths out of it: madreel
finds Godot from `MADREEL_GODOT` or the PATH, and credentials from the
operating system's credential store.

```yaml
product_name: Example Game

# What madreel may do in this repository. Leave a verb out to forbid it.
#   capture  run Godot to record a scripted run
#   cut      write videos under paths.cuts
#   ledger   write paths.ledger
#   track    read YouTube and Steam, and write paths.metrics and paths.reactions
#   report   read the ledger and metrics
allow: [capture, cut, ledger, track, report]

# Relative to the repository. Captures and cuts are large: ignore them in git.
paths:
  ledger: marketing/videos.jsonl
  metrics: marketing/metrics.jsonl
  captures: marketing/captures
  cuts: marketing/cuts
  journal: marketing/journal.jsonl   # everything madreel did here, one line each
  reactions: marketing/reactions     # a folder of its own; madreel keeps it out of git

godot:
  project: .            # the folder holding project.godot
  # export: builds/game.exe   # or record from an exported build instead

# Scripted runs. Each scene plays its camera path and calls get_tree().quit()
# when it is done. `seconds` is a safety cap, passed as --quit-after.
runs:
  showcase:
    scene: res://capture/showcase.tscn
    seconds: 40
    resolution: 1920x1080
    format: avi           # avi works in every Godot 4; ogv needs 4.5 or later
    args: ["--capture-run=showcase"]   # read with OS.get_cmdline_user_args()

cut:
  font: Arial
  loop_seconds: 0.5       # how long the vertical cut's tail fades into its start
  end_card:
    text: Wishlist on Steam
    # image: marketing/end-card.png   # a PNG instead of the text
    seconds: 3

# Where to read what people said. Each name is a plugin installed with madreel
# or beside it. Leave the block out to read none.
reactions:
  youtube-comments:
    max_threads: 500      # per video, newest first

steam:
  app_id: 480             # your game's app id
  campaign: clips         # utm_campaign on every link madreel prints
```
