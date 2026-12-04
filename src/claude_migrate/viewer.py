"""Build the single-file HTML viewer, optionally with archive data embedded."""
from __future__ import annotations

import json
from importlib import resources
from pathlib import Path

from .export import Export

PLACEHOLDER = '<script id="archive-data" type="application/json">null</script>'


def template() -> str:
    return resources.files("claude_migrate").joinpath("viewer.html").read_text(encoding="utf-8")


def viewer_data(exp: Export, include_thinking: bool = True) -> dict:
    by_id = {p.uuid: p.name for p in exp.projects}
    convs = []
    for c in exp.conversations:
        msgs = []
        for m in c.messages:
            blocks = [b for b in m.blocks if include_thinking or b.get("kind") != "thinking"]
            msgs.append({"sender": m.sender, "created_at": m.created_at, "blocks": blocks,
                         "attachments": m.attachments, "files": m.files})
        convs.append({"uuid": c.uuid, "title": c.title, "created_at": c.created_at,
                      "updated_at": c.updated_at, "project": by_id.get(c.project_uuid or ""),
                      "summary": c.summary, "messages": msgs})
    projects = [{"uuid": p.uuid, "name": p.name, "instructions": p.instructions,
                 "docs": [{"filename": d.filename, "content": d.content} for d in p.docs]}
                for p in exp.projects]
    return {"conversations": convs, "projects": projects, "memory": exp.memory}


def build_html(exp: Export | None = None, include_thinking: bool = True) -> str:
    html = template()
    if exp is None:
        return html
    payload = json.dumps(viewer_data(exp, include_thinking), ensure_ascii=False)
    # "<" only ever appears inside JSON strings, so escaping all of them is safe
    # and stops "</script>" or "<!--" inside chat text from breaking the tag.
    payload = payload.replace("<", "\\u003c")
    tag = f'<script id="archive-data" type="application/json">{payload}</script>'
    if PLACEHOLDER not in html:
        raise RuntimeError("viewer.html is missing the archive-data placeholder")
    return html.replace(PLACEHOLDER, tag, 1)


def write_html(path: str | Path, exp: Export | None = None, include_thinking: bool = True) -> Path:
    p = Path(path).expanduser()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(build_html(exp, include_thinking), encoding="utf-8")
    return p
