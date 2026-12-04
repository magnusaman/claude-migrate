---
name: restore-claude-account
description: Recreate projects, memory and chats in a new Claude account from a claude-migrate restore kit, using the browser. Use when the user says "restore my kit", "move my chats to the new account" or points at a restore-kit folder.
---

# Restore a Claude account from a restore kit

The kit comes from `claude-migrate kit` (or `claude-migrate fetch … --then-kit`).
`restore_plan.json` lists everything to create. Carry it out in the user's
**new** account through the browser, in order, and record progress in the plan
so the run can resume.

## Before you start

1. **Find the kit** and read `restore_plan.json` and `RESTORE_PLAN.md`.
2. **Whose data is it?** If the old account was shared, ask once whose chats and
   memory to bring. Rebuild the kit with `--exclude-pattern` and `--memory-exclude`
   rather than filtering by hand. Never import someone else's memory.
3. **Summaries.** Chats with `"needs_summary": true` have the middle of their
   transcript cut. Write the summary from the transcript using `HANDOFF_PROMPT.md`
   and save it with `claude-migrate kit-summary KIT ORDER summary.md` (summaries
   survive rebuilds). On the Free plan, rebuild with `--compact` so each handoff
   is about 10k characters.
4. **Confirm the account.** Open claude.ai and check Settings → Account. The
   organisation ID must differ from the old one. The user signs in; never type
   passwords or codes.
5. **Things the export leaves out.** Check the old account (if still reachable)
   for: Docs/artifacts (Artifacts page), desktop or Claude Code sessions (they
   are not in the export; the user may need to give you a session link), and
   files attached to chats. Save documents with each doc's Export menu.

## How to attach a handoff in the browser

The browser tools can't open the OS file picker. Attach files by setting the
composer's file input from page JavaScript:

```js
const inp = document.querySelectorAll('input[type=file]')[0];   // chat composer
const dt = new DataTransfer();
dt.items.add(new File([HANDOFF_TEXT], 'HANDOFF.md', {type: 'text/markdown'}));
inp.files = dt.files;
inp.dispatchEvent(new Event('change', {bubbles: true}));
```

Then insert the opening message with `document.execCommand('insertText', …)` on
the `[contenteditable="true"]` editor and click `button[aria-label="Send message"]`.
Use page JavaScript instead of coordinate clicks when the browser pane is hidden.

On a project page there are two file inputs. Project knowledge uses the one with
the long `accept=` list (`input[type=file]` index 1); index 0 is the composer.
Check the Files count after uploading.

Clipboard copy and paste between tabs fails when the pane is hidden, and
`window.open` replaces the tab, so put the file text straight into the
JavaScript call.

## Order of work

1. **Memory.** In a new chat, attach `memory/MEMORY_IMPORT.md` and ask Claude to
   save it. If it asks whether the data is really the user's, answer truthfully.
   Then send "continue" if it reports hitting its per-reply write limit.
2. **Projects.** Projects → New: set the name (React inputs need the native value
   setter plus an `input` event), then use "Edit instructions" and "Save
   instructions", then upload the knowledge files.
3. **Chats.** For each chat without `"created": true`: open the right project
   (or `/new`), attach `HANDOFF.md`, send `OPENING_MESSAGE.md`, wait for the
   reply, then rename the chat to the old title if the auto-title differs (the
   "…, rename session" button, then Enter). Record `"created": true` and `"new_url"`.
4. **Scheduled tasks.** Only if wanted; skip one-off tasks whose date has passed.

## Rules

- Write progress back to `restore_plan.json` after every step.
- Never delete anything in either account.
- Handoffs are redacted; don't paste secrets. If a restored chat needs a key,
  the user supplies it.
- Finish with a short list: projects, chats (with links), what was skipped and why.
