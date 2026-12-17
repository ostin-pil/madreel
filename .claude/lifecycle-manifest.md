# Lifecycle manifest: madreel

Project configuration for the lifecycle-kit skills, in the same shape as klin's,
because madreel is the same kind of repo: a public Python tool that serves game
projects and holds none of their content.

**madreel's sessions are its own.** Work here is never part of a consuming
project's session. The decision to build the tool belongs in the project that
asked for it; how the tool got built is logged here. Two repos, two logs, two
numbering sequences.

**The repository is public.** Never commit a path on someone's machine, a
secret, or any game's content, names or story. `tests/test_public.py` scans
every tracked file for the first two, and for the words listed in
`.git/info/public-deny`, which is never committed.

**Decisions, the roadmap and the logs** (session 4). What constrains the tool
and why is `docs/decisions.md`, the `issues_file`: a session files the
questions it raises there as OPEN entries, and the owner rules. What comes
next is `docs/roadmap.md`, the `plan_doc`: a session takes the top item it
can finish and says why. Every session log's header carries, under the date
and branch, the commit the branch was born from and the session's type
(build, fix, research or docs), and the log ends its body with a
**Decisions** section naming the entries it filed or recorded, or "None".
How all of these read is `.claude/rules/writing.md`.

```yaml
product_name: madreel

# git integration
remote: origin
integration_ref: origin/main
local_main: main
pr_base: main
requires_remote: true

# forge
forge: github
forge_url: https://github.com
forge_repo: ostin-pil/madreel

# branches & worktrees
branch_pattern: "feature/session-{n}-{topic}"
branch_glob: "feature/*"
docs_log_branch: "docs/session-{n}-log"
worktree_dir: .claude/worktrees
worktree_pattern: "session-{n}-{topic}"
worktree_ignore: .git/info/exclude
orphan_branch_globs: ["feature/session-*", "worktree-agent-*", "fix/*"]

# session logs
log_dir: sessions
log_archive: sessions/archive
log_index: sessions/INDEX.md
log_pattern: "{date}_session_{n}[_{suffix}].md"
log_glob: "sessions/[0-9]*_session*.md"
log_presence_regex: '^sessions/[0-9]\{4\}-[0-9]\{2\}-[0-9]\{2\}_session.*\.md$'

# build / test gate: run in order, abort on the first failure.
# No compile step; the suite is the gate. `--with .` installs the checkout, so
# the gate tests working-tree code and not whatever is installed.
code_globs: ["madreel/**/*.py", "tests/**/*.py"]
build_commands: none
test_commands:
  - uv run --with pytest --with pyyaml --with . python -m pytest tests -q

# merge
merge_strategy: merge

# prose gate: the user-facing docs, scoped by .prose-mint.toml
prose_gate: uvx --from prose-mint prose-mint bulk --strict .
prose_rule: none

# code review
code_reviewer: none
review_command: none

# commit / PR convention: matches klin and claude-plugins
commit_convention: "prefix(topic): short description"
commit_trailers: "Claude-Session: <url>"
subject_max: 72

# project knowledge & docs
issues_file: docs/decisions.md         # OPEN and PROPOSED entries are the follow-up queue
research_dir: research
reports_dir: reports
jargon_terms: [CLI, API, OAuth, PKCE, UTM, CSV, JSONL, ASS, MJPEG, OGV, PR]
plan_doc: docs/roadmap.md
writing_rule: .claude/rules/writing.md
workflow_rule: none
scratch_paths: [.claude/settings.local.json, .claude/worktrees/]
```
