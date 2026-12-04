# claude-migrate

Move your Claude chats, projects, memory and Claude Code history to a new
account.

Claude can't change an account's email, and an export can't be imported into
another account. If you're losing an account (a college or work email that
expires, say), this tool gets you as close to a move as Claude allows:

- **Chats** come back as new chats that open with a handoff: a summary of the
  goal, decisions, key details and open items, plus how the chat ended. The
  first reply picks up where you stopped.
- **Projects** come back with the same name, instructions and knowledge files,
  plus what the old project's memory knew.
- **Memory** comes back as one message you send to the new account.
- **Claude Code** history is protected from auto-deletion, backed up, and
  restored with the right paths on a new machine.
- **Everything** is also kept as a searchable offline archive.

Python 3.9+, no dependencies, runs entirely on your computer.

## Install

```
pip install git+https://github.com/magnusaman/claude-migrate
```

## Quick start

1. **Export the old account.** Settings → Privacy → Export data. You get an
   email with a link to a `manifest-….json`. Download it.
2. **Fetch everything and build the restore kit:**
   ```
   claude-migrate fetch manifest-….json --then-kit --last 20
   ```
   This opens each export link in your default browser (signed in to the old
   account), waits for each zip, then builds `restore-kit/`. Each link may only
   work once.
3. **Browse and pick** (optional):
   ```
   claude-migrate viewer path/to/export -o archive.html
   ```
   Open it, search, tick the chats you want, click **Save selection**, then run
   `claude-migrate kit path/to/export --ids-file ids.txt`.
4. **Restore.** Follow `restore-kit/RESTORE_PLAN.md` by hand, or let Claude do
   it in your browser with the skill in
   [`skills/restore-claude-account`](skills/restore-claude-account/SKILL.md):
   sign in to the new account and say "restore my kit".

## Commands

| Command | What it does |
|---|---|
| `fetch MANIFEST [--then-kit]` | Downloads every zip listed in a split-export manifest through your browser |
| `kit EXPORT` | Builds the restore kit: handoffs for the chosen chats, all projects, memory, scheduled tasks |
| `kit-summary KIT ORDER FILE` | Adds a summary to one chat's handoff (kept when the kit is rebuilt) |
| `archive EXPORT` | One Markdown file per chat, plus `archive.html` |
| `viewer [EXPORT]` | The single-file viewer, with data embedded or blank for drag-and-drop |
| `packs EXPORT` | Condensed history per project, sized for project knowledge |
| `condense PACKS` | Writes those condensed histories with the Anthropic API |
| `memory EXPORT` | `MEMORY_IMPORT.md`, plus a prompt for getting the old Claude to write out its memory |
| `cc list / protect / backup / restore` | Claude Code local history (see below) |

`EXPORT` can be the folder of downloaded zips, the manifest next to them, an
older single-zip export, or an unzipped folder. Both export formats work.

### Choosing what to bring

```
claude-migrate kit EXPORT --last 20                    # 20 most recent chats with real content
claude-migrate kit EXPORT --pick                       # choose from a numbered list
claude-migrate kit EXPORT --ids-file ids.txt           # chats ticked in the viewer
claude-migrate kit EXPORT --exclude-pattern "MIMIC|Bob" --memory-exclude "Bob"   # shared account
claude-migrate kit EXPORT --assign assign.json         # {"chat-uuid": "Project name"}
claude-migrate kit EXPORT --compact                    # short handoffs for Free-plan limits
```

**Shared accounts.** If someone else used the account too, leave their chats
out with `--exclude-pattern` (a regex over titles and text) and leave their
memory out with `--memory-exclude`. Check the memory import before sending it.

**Projects.** New exports don't record which project a chat was in. Project
memory usually names the topics, or open the old project page, then pass
`--assign`.

### Summaries for long chats

A handoff holds the whole transcript when it fits (default 120k characters).
Longer chats keep the opening and the end, and need a summary of the middle
(`needs_summary` in `restore_plan.json`). You can:

- run `kit … --api` with `ANTHROPIC_API_KEY` set, or
- paste `HANDOFF_PROMPT.md` and the handoff into any Claude chat, save the reply
  and run `claude-migrate kit-summary restore-kit ORDER summary.md`.

With `--compact`, summarised chats get only the summary plus the last messages
(about 10k characters). That keeps each restored chat's first reply cheap.

## Claude Code

Claude Code sessions live on your computer, not in your account, so switching
accounts (`/logout`, then `/login`) keeps them. Two things can still lose them:

- **Auto-delete.** Transcripts older than `cleanupPeriodDays` (default 30) are
  deleted at startup. `claude-migrate cc protect` sets it to 99999.
- **A new machine or user name.** Sessions are filed under each project's
  absolute path. Run `cc backup` on the old machine, then on the new one:
  ```
  claude-migrate cc restore claude-code-backup-….zip --map C:\Users\old=C:\Users\new --dry-run
  ```
  Only the `cwd` and `project` fields are rewritten; message text is never
  changed. Existing files are kept unless you pass `--overwrite`.

Backups leave out `.credentials.json` and your account identity, and blank
secret-looking values in MCP server settings.

## What exports don't include

Check these in the old account before it closes:

- **Docs and artifacts.** Open each from the Artifacts page and use its Export
  menu (Word, PDF or Markdown).
- **Desktop and Claude Code sessions** (Cowork, claude.ai/code). These are not
  in the export. Open each one and ask it to write a handoff of itself into a
  file.
- **Files you attached to chats.** Only file names (and some extracted text)
  are exported. Project knowledge files are included.
- **Scheduled tasks.** Exported as `routines/ROUTINES.md`; recreate the ones you
  still need.

## Privacy

Everything runs locally. Handoffs and packs mask things that look like API
keys, tokens and passwords. The archive and kit still hold your full chat
history, so keep them out of public places (`.gitignore` covers the default
folders). If you put a kit in a git repo to reach it from another machine,
make the repo private and delete it afterwards.

## Limits

- Old chats can't be imported. They come back as new chats with context.
- Each restored chat's first reply counts against the new account's usage.
- The restore skill drives claude.ai through your browser like a person would.
  It doesn't use private APIs, and it never sends anything you haven't
  reviewed in the plan.

## License

MIT
