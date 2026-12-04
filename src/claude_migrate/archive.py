"""Write a readable, searchable Markdown archive from a parsed export."""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

from .export import Conversation, Export, Message, Project

SENDER_LABEL = {"human": "You", "assistant": "Claude"}


def slugify(text: str, max_len: int = 60) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower()
    return (text[:max_len].rstrip("-")) or "untitled"


def fence(text: str, lang: str = "") -> str:
    """Wrap text in a code fence long enough not to collide with fences inside it."""
    longest = max((len(m) for m in re.findall(r"`{3,}", text)), default=2)
    f = "`" * max(3, longest + 1)
    return f"{f}{lang}\n{text.rstrip()}\n{f}"


def day(ts: str) -> str:
    return ts[:10] if ts else "unknown-date"


def chat_filename(c: Conversation) -> str:
    return f"{day(c.updated_at or c.created_at)}_{slugify(c.title)}_{(c.uuid or 'nouuid')[:8]}.md"


def render_message(m: Message, include_thinking: bool = True) -> str:
    label = SENDER_LABEL.get(m.sender, m.sender.title())
    out = [f"### {label}" + (f"  \n<sub>{m.created_at}</sub>" if m.created_at else "")]
    for b in m.blocks:
        k, text = b.get("kind"), b.get("text", "")
        if k == "text":
            if text.strip():
                out.append(text.strip())
        elif k == "thinking":
            if include_thinking and text.strip():
                out.append(f"<details><summary>Thinking</summary>\n\n{text.strip()}\n\n</details>")
        elif k == "tool_use":
            out.append(f"**Tool call: `{b.get('name') or 'tool'}`**\n\n" + fence(text, "json"))
        elif k == "tool_result":
            if text.strip():
                short = text if len(text) <= 4000 else text[:4000] + "\n… [truncated]"
                out.append(f"<details><summary>Tool result: {b.get('name') or 'tool'}</summary>\n\n"
                           + fence(short) + "\n\n</details>")
        elif k in ("document", "image"):
            out.append(f"*{text}*")
        elif k == "injected":
            continue
        elif text.strip():
            out.append(f"<details><summary>{k}</summary>\n\n{fence(text)}\n\n</details>")
    for a in m.attachments:
        body = a["content"].strip()
        if body:
            out.append(f"<details><summary>Attachment: {a['name']}</summary>\n\n{fence(body)}\n\n</details>")
        else:
            out.append(f"*Attachment: {a['name']} (content not in export)*")
    for f in m.files:
        out.append(f"*File: {f} (binary files are not included in exports)*")
    return "\n\n".join(out)


def render_conversation(c: Conversation, project: Project | None = None,
                        include_thinking: bool = True) -> str:
    head = [f"# {c.title}", "",
            f"- **Created:** {c.created_at}",
            f"- **Last updated:** {c.updated_at}",
            f"- **Messages:** {len(c.messages)}",
            f"- **Chat ID:** `{c.uuid}`"]
    if project:
        head.append(f"- **Project:** {project.name}")
    if c.summary.strip():
        head += ["", "> " + c.summary.strip().replace("\n", "\n> ")]
    body = [render_message(m, include_thinking) for m in c.messages]
    return "\n".join(head) + "\n\n---\n\n" + "\n\n---\n\n".join(body) + "\n"


def conversation_plaintext(c: Conversation) -> str:
    """Flat text used for search in the viewer."""
    parts = [c.title]
    for m in c.messages:
        for b in m.blocks:
            if b.get("kind") in ("text", "tool_use", "tool_result"):
                parts.append(b.get("text", ""))
        for a in m.attachments:
            parts.append(a["name"])
    return "\n".join(parts)


def write_archive(exp: Export, out_dir: str | Path, include_thinking: bool = True) -> dict:
    out = Path(out_dir).expanduser()
    (out / "chats").mkdir(parents=True, exist_ok=True)
    projects = exp.project_by_uuid()
    proj_dirs: dict[str, str] = {}
    used: set[str] = set()
    for p in exp.projects:
        slug = slugify(p.name)
        while slug in used:
            slug += "-" + p.uuid[:4]
        used.add(slug)
        proj_dirs[p.uuid] = slug

    index = []
    for c in exp.conversations:
        fname = chat_filename(c)
        proj = projects.get(c.project_uuid or "")
        (out / "chats" / fname).write_text(render_conversation(c, proj, include_thinking), encoding="utf-8")
        index.append({
            "uuid": c.uuid, "title": c.title, "file": f"chats/{fname}",
            "created_at": c.created_at, "updated_at": c.updated_at,
            "messages": len(c.messages),
            "project": proj.name if proj else None,
        })

    for p in exp.projects:
        pdir = out / "projects" / proj_dirs[p.uuid]
        (pdir / "docs").mkdir(parents=True, exist_ok=True)
        info = [f"# {p.name}", "", f"- **Created:** {p.created_at}", f"- **Project ID:** `{p.uuid}`"]
        if p.description.strip():
            info += ["", "## Description", "", p.description.strip()]
        info += ["", "## Instructions", "", p.instructions.strip() or "*(none)*"]
        if p.memory:
            info += ["", "## Project memory", "", p.memory]
        info += ["", "## Knowledge files", ""]
        info += [f"- [{d.filename}](docs/{d.filename})" for d in p.docs] or ["*(none in export)*"]
        chats = [e for e in index if e["project"] == p.name]
        info += ["", "## Chats in this project", ""]
        info += [f"- [{e['title']}](../../{e['file']}) — {day(e['updated_at'])}" for e in chats] \
            or ["*(export did not link any chats to this project)*"]
        (pdir / "PROJECT.md").write_text("\n".join(info) + "\n", encoding="utf-8")
        if p.instructions.strip():
            (pdir / "INSTRUCTIONS.md").write_text(p.instructions.strip() + "\n", encoding="utf-8")
        for d in p.docs:
            safe = re.sub(r"[\\/:*?\"<>|]", "_", d.filename) or "doc.txt"
            (pdir / "docs" / safe).write_text(d.content, encoding="utf-8")

    if exp.memory or exp.raw_memory is not None:
        (out / "memory").mkdir(exist_ok=True)
        (out / "memory" / "account_memory.md").write_text(
            "# Saved memory from the old account\n\n" + (exp.memory or "*(empty)*") + "\n", encoding="utf-8")
        (out / "memory" / "memories_raw.json").write_text(
            json.dumps(exp.raw_memory, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = ["# Claude chat archive", "",
             f"{len(exp.conversations)} chats, {len(exp.projects)} projects.", "",
             "| Updated | Chat | Project | Messages |", "|---|---|---|---|"]
    for e in index:
        title = e["title"].replace("|", "\\|")
        lines.append(f"| {day(e['updated_at'])} | [{title}]({e['file']}) | {e['project'] or ''} | {e['messages']} |")
    (out / "INDEX.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"chats": len(index), "projects": len(exp.projects), "out": str(out)}
