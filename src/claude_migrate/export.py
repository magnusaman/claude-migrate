"""Load and normalise a claude.ai data export.

The export is a zip (or an unzipped folder) containing some of:
  conversations.json  - list of chats with their messages
  projects.json       - list of projects with instructions and knowledge docs
  memories.json       - saved memory (shape has changed over time)
  users.json          - account info (ignored apart from the name)

Anthropic has changed field names over time, so every accessor here is
defensive: unknown shapes are kept as raw JSON rather than dropped.
"""
from __future__ import annotations

import json
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class Message:
    sender: str            # "human" | "assistant" | other
    created_at: str
    blocks: list[dict]     # normalised blocks: {"kind": ..., "text": ..., ...}
    attachments: list[dict] = field(default_factory=list)  # {"name", "content"}
    files: list[str] = field(default_factory=list)          # names only (binary not exported)


@dataclass
class Conversation:
    uuid: str
    name: str
    created_at: str
    updated_at: str
    messages: list[Message]
    project_uuid: str | None = None
    summary: str = ""

    @property
    def title(self) -> str:
        return self.name.strip() or "(untitled chat)"


@dataclass
class ProjectDoc:
    filename: str
    content: str
    created_at: str = ""


@dataclass
class Project:
    uuid: str
    name: str
    description: str
    instructions: str
    created_at: str
    updated_at: str
    docs: list[ProjectDoc]
    memory: str = ""


@dataclass
class Export:
    conversations: list[Conversation]
    projects: list[Project]
    memory: str                    # account-level memory, as text
    raw_memory: Any = None
    account_name: str = ""
    memory_files: list[dict] = field(default_factory=list)   # [{"path", "content"}]
    routines: list[dict] = field(default_factory=list)       # cloud scheduled tasks

    def project_by_uuid(self) -> dict[str, Project]:
        return {p.uuid: p for p in self.projects}


# --------------------------------------------------------------------------- loading

def _iter_json(source: Path):
    """Yield (relative_path, parsed_json) from a zip, a folder of zips, a folder or a .json.

    Handles both export formats: the old single zip with conversations.json /
    projects.json / memories.json, and the newer split export (manifest + several
    zips with projects/<uuid>.json and memories/<uuid>.json inside).
    """
    def from_zip(zf: zipfile.ZipFile, prefix: str = ""):
        for info in zf.infolist():
            if info.is_dir():
                continue
            name = info.filename
            low = name.lower()
            if low.endswith(".json"):
                with zf.open(info) as fh:
                    try:
                        yield prefix + name, json.load(fh)
                    except ValueError:
                        continue
            elif low.endswith(".zip"):
                import io
                with zf.open(info) as fh:
                    inner = zipfile.ZipFile(io.BytesIO(fh.read()))
                    yield from from_zip(inner, prefix + name + "/")

    if source.is_file() and zipfile.is_zipfile(source):
        with zipfile.ZipFile(source) as zf:
            yield from from_zip(zf)
    elif source.is_dir():
        for p in sorted(source.rglob("*")):
            low = p.name.lower()
            if low.endswith(".zip") and zipfile.is_zipfile(p):
                with zipfile.ZipFile(p) as zf:
                    yield from from_zip(zf, p.relative_to(source).as_posix() + "/")
            elif low.endswith(".json") and not low.startswith("manifest-"):
                try:
                    yield p.relative_to(source).as_posix(), json.loads(p.read_text(encoding="utf-8"))
                except ValueError:
                    continue
    elif source.is_file() and source.suffix.lower() == ".json":
        if source.name.lower().startswith("manifest-") or "data_files" in source.read_text(encoding="utf-8")[:4000]:
            # A split-export manifest: read the zips sitting next to it.
            yield from _iter_json(source.parent)
        else:
            yield source.name, json.loads(source.read_text(encoding="utf-8"))
    else:
        raise FileNotFoundError(f"Not a zip, folder or .json file: {source}")


def _s(v: Any) -> str:
    return v if isinstance(v, str) else ("" if v is None else str(v))


def _block_from_content(c: dict) -> dict:
    t = c.get("type", "")
    if t == "text":
        return {"kind": "text", "text": _s(c.get("text"))}
    if t == "thinking":
        return {"kind": "thinking", "text": _s(c.get("thinking") or c.get("text"))}
    if t == "tool_use":
        inp = c.get("input")
        return {"kind": "tool_use", "name": _s(c.get("name")),
                "text": json.dumps(inp, ensure_ascii=False, indent=2) if inp is not None else ""}
    if t == "tool_result":
        content = c.get("content")
        if isinstance(content, list):
            parts = []
            for item in content:
                if isinstance(item, dict):
                    parts.append(_s(item.get("text") or item.get("title") or item.get("url")
                                    or json.dumps(item, ensure_ascii=False)))
                else:
                    parts.append(_s(item))
            text = "\n".join(p for p in parts if p)
        else:
            text = _s(content)
        return {"kind": "tool_result", "name": _s(c.get("name")), "text": text,
                "is_error": bool(c.get("is_error"))}
    if t == "document":
        return {"kind": "document", "text": f"[document: {_s(c.get('title')) or 'file'}]"}
    if t == "image":
        return {"kind": "image", "text": "[image]"}
    if t in ("injected_prompt_block",):
        return {"kind": "injected", "text": ""}
    # Unknown block type: keep whatever text we can find.
    text = c.get("text") or c.get("content") or ""
    if not isinstance(text, str):
        text = json.dumps(text, ensure_ascii=False)
    return {"kind": t or "unknown", "text": text}


def _parse_message(m: dict) -> Message:
    blocks: list[dict] = []
    content = m.get("content")
    if isinstance(content, list) and content:
        blocks = [_block_from_content(c) for c in content if isinstance(c, dict)]
    if not any(b["kind"] == "text" and b["text"].strip() for b in blocks):
        text = _s(m.get("text"))
        if text.strip():
            # Older exports only have the flat "text" field.
            blocks = [b for b in blocks if b["kind"] != "text"] + [{"kind": "text", "text": text}]
    attachments = []
    for a in m.get("attachments") or []:
        if isinstance(a, dict):
            attachments.append({
                "name": _s(a.get("file_name") or a.get("name") or "attachment"),
                "content": _s(a.get("extracted_content")),
            })
    files = []
    for f in m.get("files") or m.get("files_v2") or []:
        if isinstance(f, dict):
            files.append(_s(f.get("file_name") or f.get("name") or "file"))
    return Message(
        sender=_s(m.get("sender") or m.get("role") or "unknown"),
        created_at=_s(m.get("created_at")),
        blocks=blocks,
        attachments=attachments,
        files=files,
    )


def _main_branch(raw: list[dict]) -> list[dict]:
    """Edited or retried messages create branches. Keep the path that ends at the
    newest message, which is what the user last saw in the chat."""
    if not raw or not any(m.get("parent_message_uuid") for m in raw):
        return sorted(raw, key=lambda m: _s(m.get("created_at")))
    by_id = {m.get("uuid"): m for m in raw}
    parents = {m.get("parent_message_uuid") for m in raw}
    leaves = [m for m in raw if m.get("uuid") not in parents] or raw
    leaf = max(leaves, key=lambda m: _s(m.get("created_at")))
    path, seen = [], set()
    cur = leaf
    while cur is not None and cur.get("uuid") not in seen:
        seen.add(cur.get("uuid"))
        path.append(cur)
        cur = by_id.get(cur.get("parent_message_uuid"))
    return list(reversed(path))


def _parse_conversation(c: dict) -> Conversation:
    raw = [m for m in c.get("chat_messages") or c.get("messages") or [] if isinstance(m, dict)]
    msgs = [_parse_message(m) for m in _main_branch(raw)]
    project = c.get("project_uuid")
    if not project and isinstance(c.get("project"), dict):
        project = c["project"].get("uuid")
    return Conversation(
        uuid=_s(c.get("uuid")),
        name=_s(c.get("name")),
        created_at=_s(c.get("created_at")),
        updated_at=_s(c.get("updated_at") or c.get("created_at")),
        messages=msgs,
        project_uuid=_s(project) or None,
        summary=_s(c.get("summary")),
    )


def _parse_project(p: dict) -> Project:
    docs = []
    for d in p.get("docs") or p.get("files") or []:
        if isinstance(d, dict):
            docs.append(ProjectDoc(
                filename=_s(d.get("filename") or d.get("file_name") or d.get("name") or "doc.txt"),
                content=_s(d.get("content") or d.get("extracted_content")),
                created_at=_s(d.get("created_at")),
            ))
    return Project(
        uuid=_s(p.get("uuid")),
        name=_s(p.get("name")) or "(untitled project)",
        description=_s(p.get("description")),
        instructions=_s(p.get("prompt_template") or p.get("instructions") or p.get("custom_instructions")),
        created_at=_s(p.get("created_at")),
        updated_at=_s(p.get("updated_at")),
        docs=docs,
    )


def _memory_text(raw: Any) -> tuple[str, dict[str, str]]:
    """Return (account memory text, {project_uuid: project memory text})."""
    account_parts: list[str] = []
    project_mem: dict[str, str] = {}

    def walk(obj: Any) -> None:
        if isinstance(obj, list):
            for x in obj:
                walk(x)
        elif isinstance(obj, dict):
            for key in ("conversations_memory", "memory", "content", "text"):
                if isinstance(obj.get(key), str) and obj[key].strip():
                    account_parts.append(obj[key].strip())
                    break
            pm = obj.get("project_memories")
            if isinstance(pm, dict):
                for k, v in pm.items():
                    if isinstance(v, str) and v.strip():
                        project_mem[k] = v.strip()
            elif isinstance(pm, list):
                for item in pm:
                    if isinstance(item, dict):
                        k = _s(item.get("project_uuid") or item.get("uuid"))
                        v = _s(item.get("memory") or item.get("content"))
                        if k and v.strip():
                            project_mem[k] = v.strip()
            for key in ("memories", "items", "files"):
                if isinstance(obj.get(key), list):
                    walk(obj[key])
        elif isinstance(obj, str) and obj.strip():
            account_parts.append(obj.strip())

    walk(raw)
    return "\n\n".join(dict.fromkeys(account_parts)), project_mem


def load_export(source: str | Path) -> Export:
    convs_raw: list = []
    projs_raw: list = []
    mem_raw: list = []
    users: list = []
    routines: list = []
    for path, data in _iter_json(Path(source).expanduser()):
        low = path.lower()
        base = low.rsplit("/", 1)[-1]
        if base == "conversations.json" and isinstance(data, list):
            convs_raw.extend(data)
        elif base == "projects.json" and isinstance(data, list):
            projs_raw.extend(data)
        elif "projects/" in low and isinstance(data, dict) and "uuid" in data:
            projs_raw.append(data)
        elif base == "memories.json" or "memories/" in low:
            mem_raw.extend(data if isinstance(data, list) else [data])
        elif base == "users.json":
            users = data if isinstance(data, list) else [data]
        elif base == "routines.json":
            r = data.get("claude_code_cloud", data) if isinstance(data, dict) else data
            routines.extend(x for x in (r if isinstance(r, list) else []) if isinstance(x, dict))

    seen = set()
    conversations = []
    for c in convs_raw:
        if isinstance(c, dict) and c.get("uuid") not in seen:
            seen.add(c.get("uuid"))
            conversations.append(_parse_conversation(c))
    conversations.sort(key=lambda c: c.updated_at, reverse=True)
    projects = [_parse_project(p) for p in projs_raw if isinstance(p, dict)]

    memory, project_mem = _memory_text(mem_raw) if mem_raw else ("", {})
    memory_files = []
    for m in mem_raw:
        for f in (m.get("memory_files") if isinstance(m, dict) else None) or []:
            if isinstance(f, dict) and _s(f.get("content")).strip():
                memory_files.append({"path": _s(f.get("path")), "content": _s(f.get("content")),
                                     "updated_at": _s(f.get("updated_at"))})
    for p in projects:
        p.memory = project_mem.get(p.uuid, "")

    name = ""
    if users and isinstance(users[0], dict):
        name = _s(users[0].get("full_name") or users[0].get("name"))

    return Export(conversations=conversations, projects=projects, memory=memory,
                  raw_memory=(mem_raw[0] if len(mem_raw) == 1 else mem_raw) if mem_raw else None,
                  account_name=name, memory_files=memory_files, routines=routines)


def project_memory_files(exp: Export, project_uuid: str) -> list[dict]:
    prefix = f"/projects/{project_uuid}/"
    return [f for f in exp.memory_files if f["path"].startswith(prefix)]


def account_memory_files(exp: Export) -> list[dict]:
    return [f for f in exp.memory_files if not f["path"].startswith("/projects/")]
