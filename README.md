# claude-migrate

Move your Claude chats, projects, memory and Claude Code history from one
account to another, as far as Claude allows.

Claude can't change an account's email, and an export can't be imported into
another account. This tool does the next best thing: your recent chats come
back in the new account as new chats that start from a handoff of where you
stopped. Your projects come back with the same instructions, files and memory,
so you can carry on working.

## What it does

| Part | Command | Result |
|---|---|---|
| Download the export | `fetch MANIFEST` | Opens each export link in your browser and collects the zips |
| Archive everything | `archive EXPORT` | One Markdown file per chat plus `archive.html`, a searchable offline viewer |
| Restore kit | `kit EXPORT` | Handoffs for the chats you pick (default: last 20), all projects, memory, scheduled tasks |
| Context packs | `packs EXPORT` | Condensed history per project, for project knowledge |
| Memory | `memory EXPORT` | `MEMORY_IMPORT.md` to paste into the new account |
| Claude Code | `cc list / protect / backup / restore` | Keeps local sessions safe and moves them between machines |

Works with both export formats: the older single zip, and the newer split
export (a `manifest-….json` plus `conversations-000.zip`, `projects-000.zip`,
`memories-000.zip` …).

## Install

```
pip install git+https://github.com/magnusaman/claude-migrate
```

Python 3.9+, no dependencies. `pip install "claude-migrate[api] @ git+…"` adds
the optional Anthropic SDK for writing summaries through the API.

## Moving to a new account

1. **Export the old account.** Settings → Privacy → Export data. You get an
   email with a link to a manifest file. Download it. Links can stop working
   after one use, so do this once.
2. **Download everything and build the kit**
   ```
   claude-migrate fetch manifest-….json --then-kit --last 20
   ```
   This opens each export link in your default browser (which must be signed in
   to the old account), waits for each zip to land in Downloads, then builds
   `restore-kit/`. If you already have the zips, run `claude-migrate kit` on the
   folder holding them, or on the manifest next to them.
3. **Choose chats** (optional). Pick by number with `--pick`. Or open
   `claude-migrate viewer EXPORT`, tick chats, click *Save selection*, and run
   `kit EXPORT --ids-file ids.txt`. Projects aren't recorded per chat in new
   exports; put a chat in a project with `--assign assign.json`
   (`{"chat-uuid": "Project name"}`).
4. **Summaries for long chats.** A handoff holds the whole transcript when it
   fits. Long chats keep the opening and the end and need a summary of the
   middle (`needs_summary` in `restore_plan.json`). Either run with `--api`, or
   paste `HANDOFF_PROMPT.md` plus the handoff into Claude and save the answer
   with `claude-migrate kit-summary restore-kit ORDER summary.md`. Summaries
   are kept when the kit is rebuilt.
5. **Restore in the new account.** Follow `RESTORE_PLAN.md`, or let Claude do
   it in your browser with the skill in `skills/restore-claude-account`
   ("restore my kit"). For each chat it opens the right project, attaches
   `HANDOFF.md`, sends `OPENING_MESSAGE.md` and renames the chat. The first
   reply recaps where you were. It records progress in `restore_plan.json`, so
   it can resume.

## Claude Code

Claude Code keeps sessions on your computer, not in your account, so switching
accounts (`/logout`, then `/login`) keeps them. Two things can still lose them:

- **The 30-day auto-delete.** Claude Code deletes transcripts older than
  `cleanupPeriodDays` (default 30) at startup. Run `claude-migrate cc protect`
  to set it to 99999.
- **A new machine or user name.** Sessions are filed under each project's full
  path. Run `claude-migrate cc backup` on the old machine, then on the new one:
  ```
  claude-migrate cc restore claude-code-backup-….zip --map C:\Users\old=C:\Users\new --dry-run
  ```
  Paths are rewritten only in the `cwd` and `project` fields; message text is
  never changed. Existing files are kept unless you pass `--overwrite`.

The backup leaves out `.credentials.json` and your account identity, and
blanks secret-looking values in MCP server settings.

Cloud Claude Code sessions (claude.ai/code) are in the account export only as
scheduled tasks (`routines/ROUTINES.md` in the kit).

## Privacy

Everything runs locally. Handoffs and packs mask things that look like API
keys, tokens and passwords. The kit and archive still hold your whole chat
history, so keep them private and out of git (`.gitignore` covers the default
folders).

## Limits

- Old chats can't be imported, so they come back as new chats with context.
- Exports don't include the files you uploaded to chats (only their names, or
  extracted text for some documents). Project knowledge files are included.
- New exports don't say which project a chat was in.
- Each restored chat's first reply counts against your usage.
