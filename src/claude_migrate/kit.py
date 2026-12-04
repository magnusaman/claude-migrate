"""Build a restore kit: everything needed to recreate chosen chats and all
projects in a new account so work can continue where it stopped.

kit/
  restore_plan.json          machine-readable plan (used by the restore skill)
  RESTORE_PLAN.md            the same plan as a checklist for doing it by hand
  memory/MEMORY_IMPORT.md    paste into one chat in the new account
  projects/<slug>/
    INSTRUCTIONS.md          paste into the project's instructions
    knowledge/…              upload to the project's knowledge
  chats/NN-<slug>/
    HANDOFF.md               attach to the first message of the new chat
    OPENING_MESSAGE.md       the first message to send
  routines/ROUTINES.md       old scheduled tasks, to recreate if still wanted

Old chats cannot be imported, so each new chat starts from a handoff: a
summary of the goal, state, decisions and open items, plus as much of the
real transcript as fits (always including the end, where work stopped).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .archive import day, slugify
from .export import (Conversation, Export, account_memory_files, project_memory_files)
from .memory import IMPORT_HEADER
from .packs import _middle_cut, compact_chat

SUMMARY_MARK = "<!-- HANDOFF-SUMMARY: replace this line with the condensed summary -->"

HANDOFF_PROMPT = """You are writing a handoff so a fresh Claude chat can continue an old one
seamlessly. Read the transcript and write Markdown with exactly these sections:

### Goal
What the user is trying to achieve in this chat, in 1–3 lines.

### Where we stopped
The state at the end of the chat: what was just done, what the last message
asked or delivered, and anything left half-finished. Be specific.

### Key facts and decisions
Bullets: decisions made, constraints, names, numbers, file names, paths,
commands, URLs, settings and short code that would be painful to rediscover.
Note where an earlier decision was later reversed.

### Files and artifacts
What was produced or uploaded (names and what each is), and where it lives
if the transcript says.

### Open items / next steps
What remains, in order.

### How the user likes this done
Preferences about style, format or approach the user stated in this chat.

Rules: dense and specific, no filler, nothing invented. Under {max_words} words.
"""

OPENING = """This chat continues "{title}" from my old Claude account (last active {date}). I've moved accounts and can't bring the original chat over.

The attached HANDOFF.md has a summary of where we were and the transcript, including how it ended. Read it fully, then reply with:
1. A short recap of the goal and exactly where we left off.
2. The open items.
3. The next step you'd take.

Don't redo finished work. After that, carry on with me as if this were the same chat."""


def has_content(c: Conversation, min_chars: int = 40) -> bool:
    """False for chats that hold only file stubs or nothing (common for untitled ones)."""
    n = 0
    for m in c.messages:
        for b in m.blocks:
            if b.get("kind") == "text":
                n += len((b.get("text") or "").strip())
                if n >= min_chars:
                    return True
    return False


def _matches(c: Conversation, pattern: re.Pattern | None) -> bool:
    if not pattern:
        return False
    if pattern.search(c.title):
        return True
    return any(pattern.search(b.get("text") or "") for m in c.messages for b in m.blocks)


def select_chats(exp: Export, last: int = 20, ids: list[str] | None = None,
                 min_messages: int = 2, skip_untitled_short: bool = True,
                 exclude: list[str] | None = None, exclude_pattern: str | None = None) -> list[Conversation]:
    """Pick chats to restore. `exclude` takes ids, 8-char prefixes or exact titles;
    `exclude_pattern` is a regex matched against titles and message text (useful when
    an account was shared and someone else's chats must stay behind)."""
    skip = {x.strip() for x in (exclude or []) if x.strip()}
    pat = re.compile(exclude_pattern, re.I) if exclude_pattern else None

    def excluded(c: Conversation) -> bool:
        return c.uuid in skip or c.uuid[:8] in skip or c.title in skip or _matches(c, pat)

    if ids:
        want = {i.strip() for i in ids if i.strip()}
        return [c for c in exp.conversations
                if (c.uuid in want or c.uuid[:8] in want or c.title in want) and not excluded(c)]
    out = []
    for c in exp.conversations:
        if len(c.messages) < min_messages or not has_content(c) or excluded(c):
            continue
        if skip_untitled_short and not c.name.strip() and len(c.messages) <= 2:
            continue
        out.append(c)
        if len(out) >= last:
            break
    return out


def pick_interactive(exp: Export, default_last: int = 20) -> list[Conversation]:
    convs = [c for c in exp.conversations if c.messages]
    for i, c in enumerate(convs, 1):
        print(f"{i:3d}. {day(c.updated_at)}  {len(c.messages):4d} msgs  {c.title}")
    raw = input(f"\nChats to restore (e.g. 1-20,25,31; Enter = 1-{min(default_last, len(convs))}): ").strip()
    if not raw:
        raw = f"1-{min(default_last, len(convs))}"
    chosen: list[int] = []
    for part in raw.replace(" ", "").split(","):
        if "-" in part:
            a, b = part.split("-", 1)
            chosen.extend(range(int(a), int(b) + 1))
        elif part:
            chosen.append(int(part))
    return [convs[i - 1] for i in dict.fromkeys(chosen) if 1 <= i <= len(convs)]


def build_handoff_transcript(c: Conversation, budget: int) -> tuple[str, bool]:
    """Whole compact transcript if it fits; otherwise the opening exchange plus as
    many of the final messages as fit. Returns (text, was_abridged)."""
    full = compact_chat(c)
    if len(full) <= budget:
        return full, False
    # Rebuild message by message.
    pieces = compact_chat(c).split("\n\n**")
    head, msgs = pieces[0], ["**" + p for p in pieces[1:]]
    if not msgs:
        return _middle_cut(full, budget), True
    first = msgs[:2]
    tail: list[str] = []
    used = len(head) + sum(len(m) for m in first) + 200
    for m in reversed(msgs[2:]):
        m2 = m if len(m) < budget // 4 else _middle_cut(m, budget // 4)
        if used + len(m2) > budget:
            break
        tail.insert(0, m2)
        used += len(m2)
    omitted = len(msgs) - len(first) - len(tail)
    text = "\n\n".join([head] + first + [f"*… {omitted} messages in the middle omitted; "
                                         f"the summary above covers them …*"] + tail)
    return text, True


def tail_transcript(c: Conversation, chars: int) -> str:
    """Only the last messages, up to `chars` characters: for compact handoffs."""
    msgs = ["**" + p for p in compact_chat(c).split("\n\n**")[1:]]
    tail: list[str] = []
    used = 0
    for m in reversed(msgs):
        m2 = _middle_cut(m, max(1500, chars // 4))
        if used + len(m2) > chars and tail:
            break
        tail.insert(0, m2)
        used += len(m2)
    return "\n\n".join(tail)


def write_kit(exp: Export, chats: list[Conversation], out_dir: str | Path,
              chat_projects: dict[str, str] | None = None, budget: int = 120_000,
              max_words: int = 900, extra_memory: list[str] = (),
              memory_exclude: str | None = None, compact: bool = False,
              tail_chars: int = 6000) -> dict:
    """Build the kit.

    memory_exclude: regex; memory files whose path or text matches are left out
    (e.g. another person's details on a shared account).
    compact: summarised chats get summary + the last messages only (about 10k
    characters), which keeps each restored chat's first message cheap.
    """
    """chat_projects maps chat uuid (or 8-char prefix) -> project name in the new account."""
    out = Path(out_dir).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    chat_projects = chat_projects or {}
    plan: dict = {"version": 1, "account_name": exp.account_name,
                  "projects": [], "chats": [], "memory": None, "routines": []}

    # ---- projects (all of them)
    used = set()
    for p in exp.projects:
        slug = slugify(p.name)
        while slug in used:
            slug += "-" + p.uuid[:4]
        used.add(slug)
        pdir = out / "projects" / slug
        kdir = pdir / "knowledge"
        kdir.mkdir(parents=True, exist_ok=True)
        files = []
        for d in p.docs:
            safe = re.sub(r"[\\/:*?\"<>|]", "_", d.filename.split("/")[-1]) or "doc.txt"
            (kdir / safe).write_text(d.content, encoding="utf-8")
            files.append(f"projects/{slug}/knowledge/{safe}")
        mem_parts = []
        if p.memory.strip():
            mem_parts.append("## Project memory summary\n\n" + p.memory.strip())
        for f in project_memory_files(exp, p.uuid):
            rel = f["path"].split(f"/projects/{p.uuid}/", 1)[-1]
            mem_parts.append(f"## {rel}\n\n{f['content'].strip()}")
        if mem_parts:
            (kdir / "PROJECT_MEMORY.md").write_text(
                f"# {p.name} — what the old account remembered about this project\n\n"
                + "\n\n".join(mem_parts) + "\n", encoding="utf-8")
            files.append(f"projects/{slug}/knowledge/PROJECT_MEMORY.md")
        instr = p.instructions.strip()
        note = ("Files named PROJECT_MEMORY.md and HANDOFF*.md in this project's knowledge "
                "were carried over from my old Claude account. Treat them as background on "
                "my ongoing work and use them when I refer to earlier decisions.")
        instr = (instr + "\n\n" + note) if instr else note
        (pdir / "INSTRUCTIONS.md").write_text(instr + "\n", encoding="utf-8")
        plan["projects"].append({"name": p.name, "description": p.description,
                                 "instructions_file": f"projects/{slug}/INSTRUCTIONS.md",
                                 "knowledge_files": files, "old_uuid": p.uuid})

    proj_names = {p["name"] for p in plan["projects"]}

    # ---- chats
    width = len(str(len(chats)))
    for i, c in enumerate(chats, 1):
        slug = f"{i:0{width}d}-{slugify(c.title, 50)}"
        cdir = out / "chats" / slug
        cdir.mkdir(parents=True, exist_ok=True)
        transcript, abridged = build_handoff_transcript(c, budget)
        saved = out / "summaries" / f"{c.uuid}.md"
        if compact and saved.exists():
            transcript, abridged = tail_transcript(c, tail_chars), True
        if saved.exists():
            summary, summarised = saved.read_text(encoding="utf-8").strip(), True
        elif abridged:
            summary, summarised = SUMMARY_MARK, False
        else:
            summary, summarised = ("*No separate summary: the complete transcript is below. "
                                   "Read all of it before replying.*"), False
        handoff = "\n".join([
            f"# Handoff: {c.title}", "",
            f"- Original chat started {day(c.created_at)}, last active {day(c.updated_at)}",
            f"- {len(c.messages)} messages in the original" + (" (transcript below is abridged)" if abridged else ""),
            "- Thinking and long tool outputs are removed; `[document: …]` and `[file …]` mark "
            "uploads whose contents are not included.", "",
            "## Summary", "", summary, "",
            "## Transcript" if not (compact and saved.exists()) else "## The last messages before we stopped",
            "", transcript, ""])
        (cdir / "HANDOFF.md").write_text(handoff, encoding="utf-8")
        title_date = day(c.updated_at)
        (cdir / "OPENING_MESSAGE.md").write_text(OPENING.format(title=c.title, date=title_date) + "\n",
                                                 encoding="utf-8")
        project = chat_projects.get(c.uuid) or chat_projects.get(c.uuid[:8])
        if project and project not in proj_names:
            project = None
        plan["chats"].append({
            "order": i, "title": c.title, "old_uuid": c.uuid, "updated_at": c.updated_at,
            "messages": len(c.messages), "project": project,
            "handoff_file": f"chats/{slug}/HANDOFF.md",
            "opening_message_file": f"chats/{slug}/OPENING_MESSAGE.md",
            "abridged": abridged, "summarised": summarised,
            "needs_summary": abridged and not summarised,
            "handoff_chars": len(handoff),
        })
    (out / "HANDOFF_PROMPT.md").write_text(HANDOFF_PROMPT.format(max_words=max_words), encoding="utf-8")

    # ---- memory
    mdir = out / "memory"
    mdir.mkdir(exist_ok=True)
    sections = []
    mpat = re.compile(memory_exclude, re.I) if memory_exclude else None
    acct = [f for f in account_memory_files(exp)
            if not (mpat and (mpat.search(f["path"]) or mpat.search(f["content"])))]
    if acct:
        sections.append("## Memory files\n\n" + "\n\n".join(
            f"### {f['path']}\n\n{f['content'].strip()}" for f in acct))
    elif exp.memory.strip() and not (mpat and mpat.search(exp.memory)):
        sections.append("## Saved memory\n\n" + exp.memory.strip())
    for j, t in enumerate(extra_memory, 1):
        if t.strip():
            sections.append(f"## Memory as written out by the old Claude ({j})\n\n{t.strip()}")
    if sections:
        (mdir / "MEMORY_IMPORT.md").write_text(IMPORT_HEADER + "\n\n".join(sections) + "\n", encoding="utf-8")
        plan["memory"] = "memory/MEMORY_IMPORT.md"

    # ---- routines (scheduled tasks)
    if exp.routines:
        rdir = out / "routines"
        rdir.mkdir(exist_ok=True)
        lines = ["# Scheduled tasks from the old account", "",
                 "Recreate only the ones you still need; one-off tasks whose date has passed can be skipped.", ""]
        for r in exp.routines:
            sched = r.get("schedule") or {}
            lines += [f"## {r.get('name')}", "",
                      f"- Enabled: {r.get('enabled')}",
                      f"- Schedule: {sched.get('cron') or ''} {sched.get('run_once_at') or ''}".rstrip(),
                      "", "```", str(r.get("prompt") or ""), "```", ""]
            plan["routines"].append({"name": r.get("name"), "enabled": r.get("enabled"),
                                     "schedule": sched})
        (rdir / "ROUTINES.md").write_text("\n".join(lines), encoding="utf-8")

    (out / "restore_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "RESTORE_PLAN.md").write_text(render_plan_md(plan), encoding="utf-8")
    return plan


def render_plan_md(plan: dict) -> str:
    L = ["# Restore plan", "",
         "Do these in order in the NEW account. Tick each box as you go.", "",
         "## 1. Memory", ""]
    if plan.get("memory"):
        L.append(f"- [ ] New chat → paste `{plan['memory']}` as the message → let Claude save it")
    else:
        L.append("- (no memory in export)")
    L += ["", "## 2. Projects", ""]
    for p in plan["projects"]:
        L.append(f"- [ ] Create project **{p['name']}**")
        L.append(f"  - Instructions: paste `{p['instructions_file']}`")
        for f in p["knowledge_files"]:
            L.append(f"  - Upload `{f}`")
    L += ["", "## 3. Chats", "",
          "For each: open the project (or a plain new chat), attach HANDOFF.md, paste "
          "OPENING_MESSAGE.md, send, then rename the chat to the title shown.", ""]
    for c in plan["chats"]:
        where = f"in **{c['project']}**" if c.get("project") else "(no project)"
        L.append(f"- [ ] {c['order']}. **{c['title']}** {where} — `{c['handoff_file']}`")
    if plan.get("routines"):
        L += ["", "## 4. Scheduled tasks (optional)", "", "See `routines/ROUTINES.md`."]
    return "\n".join(L) + "\n"


def insert_summary(kit_dir: str | Path, order: int, summary: str) -> Path:
    """Put a condensed summary into one chat's HANDOFF.md and mark it in the plan."""
    root = Path(kit_dir).expanduser()
    plan = json.loads((root / "restore_plan.json").read_text(encoding="utf-8"))
    entry = next(c for c in plan["chats"] if c["order"] == order)
    (root / "summaries").mkdir(exist_ok=True)
    (root / "summaries" / f"{entry['old_uuid']}.md").write_text(summary.strip() + "\n", encoding="utf-8")
    path = root / entry["handoff_file"]
    text = path.read_text(encoding="utf-8")
    if SUMMARY_MARK in text:
        text = text.replace(SUMMARY_MARK, summary.strip(), 1)
    else:
        text = re.sub(r"(## Summary\n\n)(.*?)(\n## Transcript)",
                      lambda m: m.group(1) + summary.strip() + "\n" + m.group(3), text, count=1, flags=re.S)
    path.write_text(text, encoding="utf-8")
    entry["summarised"] = True
    entry["needs_summary"] = False
    entry["handoff_chars"] = len(text)
    (root / "restore_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def summarise_with_api(kit_dir: str | Path, model: str, max_words: int = 900,
                       overwrite: bool = False, log=print) -> None:
    try:
        import anthropic  # type: ignore
    except ImportError as e:  # pragma: no cover
        raise SystemExit("API mode needs the SDK:  pip install 'claude-migrate[api]'") from e
    import os
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise SystemExit("Set ANTHROPIC_API_KEY first, or summarise in a Claude chat using HANDOFF_PROMPT.md.")
    client = anthropic.Anthropic()
    root = Path(kit_dir).expanduser()
    plan = json.loads((root / "restore_plan.json").read_text(encoding="utf-8"))
    prompt = HANDOFF_PROMPT.format(max_words=max_words)
    for c in plan["chats"]:
        if c.get("summarised") and not overwrite:
            continue
        log(f"summarising {c['order']}. {c['title']}")
        text = (root / c["handoff_file"]).read_text(encoding="utf-8")
        transcript = text.split("## Transcript", 1)[-1]
        msg = client.messages.create(model=model, max_tokens=4000, system=prompt,
                                     messages=[{"role": "user", "content": f"<transcript>\n{transcript}\n</transcript>"}])
        summary = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
        insert_summary(root, c["order"], summary)
