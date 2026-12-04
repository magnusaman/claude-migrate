"""Carry saved memory from the old account to the new one.

The export's memories.json is not always complete, so the reliable recipe is:
  1. Run ASK_OLD_CLAUDE.md in the old account and save its answer.
  2. `claude-migrate memory EXPORT --extra answer.md` merges both sources.
  3. Paste MEMORY_IMPORT.md into a new chat in the new account.
"""
from __future__ import annotations

from pathlib import Path

from .export import Export

ASK_OLD_CLAUDE = """Please write out everything you have saved in memory about me, as plain
Markdown, so I can move it to a new Claude account. Include:

- every memory file or note you have, grouped by its topic, person or project,
  with each fact on its own line, worded as it is stored;
- my saved preferences for how you should respond;
- the names and one-line descriptions of my Projects.

Do not summarise or drop anything, and do not add anything that is not saved.
Put the whole answer in one code block so I can copy it.
"""

IMPORT_HEADER = """I've moved to this account from an old Claude account that I'm losing access to.
Below is what the old account had saved about me. Please save it to your memory,
keeping the same facts and preferences, and organise it the way you normally would.
Skip anything you aren't able to save, and tell me what you skipped.

"""


def build_import(exp: Export | None, extra_texts: list[str]) -> str:
    sections: list[str] = []
    if exp and exp.memory.strip():
        sections.append("## Saved memory (from the account export)\n\n" + exp.memory.strip())
    if exp:
        pm = [(p.name, p.memory) for p in exp.projects if p.memory.strip()]
        if pm:
            sections.append("## Project memory\n\n" + "\n\n".join(f"### {n}\n\n{m.strip()}" for n, m in pm))
        if exp.projects:
            sections.append("## My Projects\n\n" + "\n".join(
                f"- {p.name}" + (f" — {p.description.strip().splitlines()[0]}" if p.description.strip() else "")
                for p in exp.projects))
    for i, t in enumerate(extra_texts, 1):
        if t.strip():
            sections.append(f"## Memory as written out by the old Claude (source {i})\n\n" + t.strip())
    if not sections:
        return ""
    return IMPORT_HEADER + "\n\n".join(sections) + "\n"


def write_memory(exp: Export | None, out_dir: str | Path, extra: list[str | Path] = ()) -> dict:
    out = Path(out_dir).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    (out / "ASK_OLD_CLAUDE.md").write_text(ASK_OLD_CLAUDE, encoding="utf-8")
    texts = [Path(p).expanduser().read_text(encoding="utf-8") for p in extra]
    body = build_import(exp, texts)
    if body:
        (out / "MEMORY_IMPORT.md").write_text(body, encoding="utf-8")
    return {"memory_import": bool(body), "chars": len(body), "out": str(out)}
