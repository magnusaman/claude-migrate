---
name: restore-claude-account
description: Recreate projects, memory and chats in a new Claude account from a claude-migrate restore kit, using the browser. Use when the user says "restore my kit", "move my chats to the new account" or points at a restore-kit folder.
---

# Restore a Claude account from a restore kit

The kit comes from `claude-migrate kit` (or `claude-migrate fetch … --then-kit`).
Its `restore_plan.json` lists everything to create. Your job is to carry it out
in the user's **new** account through the browser, in order, and keep the plan
updated so the run can be resumed.

## Before you start

1. Find the kit. Ask for the folder if it isn't attached or connected. Read
   `restore_plan.json` and `RESTORE_PLAN.md`.
2. Check every chat with `"needs_summary": true`. Its HANDOFF.md still has the
   `<!-- HANDOFF-SUMMARY … -->` line, and its transcript is missing the middle.
   Write the summary yourself from the transcript using `HANDOFF_PROMPT.md`, then
   save it with `claude-migrate kit-summary KIT ORDER summary.md` (or edit the file
   directly and set `summarised: true`). Don't create a chat whose handoff has no summary.
3. Open claude.ai in the browser. **Confirm the account shown is the new one**
   (Settings → Account shows the email). Never act in the old account, except to
   read which chats belong to which project if the user asks you to fill in
   `project` fields. The user signs in. Never type passwords or codes.
4. Tell the user what you are about to create (counts of projects and chats) and
   start. One confirmation is enough for the whole run, because the user asked for it.

## Order of work

### 1. Memory
New chat → attach or paste `memory/MEMORY_IMPORT.md` → send. Wait for Claude to
finish saving, then delete nothing. Record `"memory_done": true` in the plan.

### 2. Projects (every entry in `projects`)
- Create the project with the same name (and description if set).
- Paste `INSTRUCTIONS.md` into the project instructions.
- Upload every file in `knowledge_files`.
- Record `"created": true` on the project entry.

### 3. Chats (in `order`, oldest last is fine, but follow the plan order)
For each chat without `"created": true`:
1. Open the right place: the project named in `project`, or a plain new chat if it is null.
2. Attach `HANDOFF.md`, paste the text of `OPENING_MESSAGE.md`, send.
3. Wait for the reply. Check that it recaps the right work. If it clearly
   misread the handoff, say so in the chat and ask it to re-read.
4. Rename the chat to the plan's `title` (chat menu → Rename).
5. Record `"created": true` and the new chat URL as `"new_url"`.

Each first reply uses the user's message limit. With many chats, tell the user
how far you got if limits are hit, and resume later from the first chat without `created`.

### 4. Scheduled tasks
Only if the user wants them: `routines/ROUTINES.md`. One-off tasks whose date has
passed should be skipped. Recreate the rest with the scheduling tools available.

## Rules
- Write progress back to `restore_plan.json` after every step, so a rerun skips finished work.
- Never delete anything in either account.
- Don't paste secrets. Handoffs are already redacted. If a reply asks for a key, the user supplies it.
- When done, give the user a short list: projects created, chats created (with links), anything skipped and why.
