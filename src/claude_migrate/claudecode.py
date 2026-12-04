"""Back up, protect and restore Claude Code's local history.

Claude Code keeps sessions on disk, not in your account:
  ~/.claude/projects/<encoded-path>/<session>.jsonl   one file per session
  ~/.claude/history.jsonl                            prompt history (for up-arrow / resume)
  ~/.claude/settings.json, CLAUDE.md, commands/, agents/, skills/ …
  ~/.claude.json                                     per-project trust, MCP servers, account

Switching accounts on the same machine keeps these files, but two things can
lose them: the default 30-day `cleanupPeriodDays` purge, and moving to another
machine or user name (sessions are filed under the project's absolute path).
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import platform
import re
import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path

# Never copied into a backup: auth secrets and disposable caches.
EXCLUDE_NAMES = {".credentials.json", "credentials.json"}
EXCLUDE_DIRS = {"statsig", "telemetry", "debug", "shell-snapshots", "ide", "cache", "__pycache__"}
SECRET_KEY_RE = re.compile(r"(token|apikey|api_key|secret|password|oauth|primaryApiKey|customApiKey)", re.I)
ACCOUNT_KEYS = {"oauthAccount", "userID", "primaryApiKey", "customApiKeyResponses", "anonymousId"}
SAFE_DAYS = 99999


def claude_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude").expanduser()


def claude_json_path() -> Path:
    cfg = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(cfg) / ".claude.json") if cfg else Path.home() / ".claude.json"


def encode_project_path(path: str) -> str:
    """Claude Code's folder name for a project: every non-alphanumeric char becomes '-'."""
    return re.sub(r"[^A-Za-z0-9]", "-", path)


def now_stamp() -> str:
    return _dt.datetime.now().strftime("%Y%m%d-%H%M%S")


# ----------------------------------------------------------------------------- listing

@dataclass
class ProjectHistory:
    folder: str
    cwd: str | None
    sessions: int
    last_modified: float
    bytes: int


def _first_cwd(jsonl: Path) -> str | None:
    try:
        with jsonl.open(encoding="utf-8", errors="replace") as fh:
            for i, line in enumerate(fh):
                if i > 200:
                    break
                try:
                    obj = json.loads(line)
                except ValueError:
                    continue
                if isinstance(obj, dict) and isinstance(obj.get("cwd"), str):
                    return obj["cwd"]
    except OSError:
        pass
    return None


def list_history(cdir: Path | None = None) -> list[ProjectHistory]:
    cdir = cdir or claude_dir()
    root = cdir / "projects"
    out = []
    if not root.is_dir():
        return out
    for d in sorted(root.iterdir()):
        if not d.is_dir():
            continue
        sessions = [p for p in d.glob("*.jsonl") if not p.name.startswith("agent-")]
        all_files = [p for p in d.rglob("*") if p.is_file()]
        cwd = next((c for c in (_first_cwd(s) for s in sessions[:5]) if c), None)
        out.append(ProjectHistory(
            folder=d.name, cwd=cwd, sessions=len(sessions),
            last_modified=max((p.stat().st_mtime for p in all_files), default=0),
            bytes=sum(p.stat().st_size for p in all_files)))
    return out


# ----------------------------------------------------------------------------- protect

def protect(cdir: Path | None = None, days: int = SAFE_DAYS) -> dict:
    """Raise cleanupPeriodDays so Claude Code stops deleting old transcripts."""
    cdir = cdir or claude_dir()
    cdir.mkdir(parents=True, exist_ok=True)
    path = cdir / "settings.json"
    data, backup = {}, None
    if path.exists():
        raw = path.read_text(encoding="utf-8")
        try:
            data = json.loads(raw) if raw.strip() else {}
        except ValueError as e:
            raise SystemExit(f"{path} is not valid JSON; fix it by hand first ({e})")
        backup = path.with_name(f"settings.json.bak-{now_stamp()}")
        backup.write_text(raw, encoding="utf-8")
    before = data.get("cleanupPeriodDays")
    data["cleanupPeriodDays"] = days
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return {"settings": str(path), "before": before, "after": days,
            "backup": str(backup) if backup else None}


# ----------------------------------------------------------------------------- backup

def sanitize_claude_json(data: dict) -> dict:
    """Keep per-project settings and MCP servers; drop account identity and secrets."""
    def scrub(obj):
        if isinstance(obj, dict):
            return {k: ("<removed>" if SECRET_KEY_RE.search(k) and isinstance(v, str) else scrub(v))
                    for k, v in obj.items()}
        if isinstance(obj, list):
            return [scrub(x) for x in obj]
        return obj
    kept = {k: v for k, v in data.items() if k not in ACCOUNT_KEYS}
    # MCP env values often hold API keys; keep the names, blank the values.
    return scrub(kept)


def backup(dest: str | Path | None = None, cdir: Path | None = None,
           include_claude_json: bool = True) -> dict:
    cdir = cdir or claude_dir()
    if not cdir.is_dir():
        raise SystemExit(f"No Claude Code folder at {cdir}")
    dest = Path(dest or Path.cwd() / f"claude-code-backup-{now_stamp()}.zip").expanduser()
    dest.parent.mkdir(parents=True, exist_ok=True)
    history = list_history(cdir)
    manifest = {
        "created_at": _dt.datetime.now().isoformat(timespec="seconds"),
        "platform": platform.system(), "home": str(Path.home()), "claude_dir": str(cdir),
        "projects": {h.folder: {"cwd": h.cwd, "sessions": h.sessions} for h in history},
        "files": 0, "skipped": [],
    }
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(cdir.rglob("*")):
            rel = path.relative_to(cdir)
            if rel.parts and rel.parts[0] in EXCLUDE_DIRS:
                continue
            if path.is_dir() or path.is_symlink() or path.name in EXCLUDE_NAMES:
                if path.name in EXCLUDE_NAMES:
                    manifest["skipped"].append(str(rel))
                continue
            try:
                zf.write(path, f"claude/{rel.as_posix()}")
                manifest["files"] += 1
            except OSError as e:
                manifest["skipped"].append(f"{rel} ({e})")
        cj = claude_json_path()
        if include_claude_json and cj.exists():
            try:
                data = json.loads(cj.read_text(encoding="utf-8"))
                zf.writestr("claude.json", json.dumps(sanitize_claude_json(data), indent=2))
            except ValueError:
                manifest["skipped"].append(".claude.json (invalid JSON)")
        zf.writestr("manifest.json", json.dumps(manifest, indent=2))
    return {"backup": str(dest), "files": manifest["files"],
            "projects": len(history), "sessions": sum(h.sessions for h in history),
            "size_mb": round(dest.stat().st_size / 1e6, 2), "skipped": manifest["skipped"]}


# ----------------------------------------------------------------------------- restore

def parse_maps(maps: list[str]) -> list[tuple[str, str]]:
    out = []
    for m in maps:
        if "=" not in m:
            raise SystemExit(f"--map needs OLD=NEW, got {m!r}")
        old, new = m.split("=", 1)
        out.append((old, new))
    # Longest prefix first so nested mappings win.
    return sorted(out, key=lambda p: len(p[0]), reverse=True)


def remap_path(path: str, maps: list[tuple[str, str]]) -> str:
    """Replace a leading path prefix (whole path components only)."""
    for old, new in maps:
        base = old.rstrip("/\\")
        if path == base or path.startswith(base + "/") or path.startswith(base + "\\"):
            rest = path[len(base):]
            new_base = new.rstrip("/\\")
            if "\\" in new_base and "/" not in new_base:
                rest = rest.replace("/", "\\")
            elif "/" in new_base:
                rest = rest.replace("\\", "/")
            return new_base + rest
    return path


def _rewrite_jsonl(data: bytes, maps: list[tuple[str, str]], keys=("cwd", "project")) -> bytes:
    if not maps:
        return data
    out_lines = []
    for line in data.decode("utf-8", errors="surrogateescape").splitlines(keepends=True):
        stripped = line.strip()
        if not stripped:
            out_lines.append(line)
            continue
        try:
            obj = json.loads(stripped)
        except ValueError:
            out_lines.append(line)
            continue
        changed = False
        if isinstance(obj, dict):
            for k in keys:
                v = obj.get(k)
                if isinstance(v, str):
                    nv = remap_path(v, maps)
                    if nv != v:
                        obj[k] = nv
                        changed = True
        out_lines.append(json.dumps(obj, ensure_ascii=False) + "\n" if changed else line)
    return "".join(out_lines).encode("utf-8", errors="surrogateescape")


def restore(backup_zip: str | Path, maps: list[str] = (), cdir: Path | None = None,
            dry_run: bool = False, overwrite: bool = False, log=print) -> dict:
    cdir = cdir or claude_dir()
    pairs = parse_maps(list(maps))
    stats = {"written": 0, "same": 0, "kept_existing": 0, "renamed_projects": {}, "history_lines_added": 0}
    with zipfile.ZipFile(Path(backup_zip).expanduser()) as zf:
        manifest = json.loads(zf.read("manifest.json")) if "manifest.json" in zf.namelist() else {"projects": {}}
        folder_map: dict[str, str] = {}
        for folder, info in manifest.get("projects", {}).items():
            cwd = info.get("cwd")
            if cwd and pairs:
                new_cwd = remap_path(cwd, pairs)
                if new_cwd != cwd:
                    folder_map[folder] = encode_project_path(new_cwd)
        stats["renamed_projects"] = folder_map

        for name in zf.namelist():
            if not name.startswith("claude/") or name.endswith("/"):
                continue
            rel = Path(*name[len("claude/"):].split("/"))
            if rel.parts[0] == "projects" and len(rel.parts) > 1 and rel.parts[1] in folder_map:
                rel = Path("projects", folder_map[rel.parts[1]], *rel.parts[2:])
            data = zf.read(name)
            if rel.suffix == ".jsonl":
                data = _rewrite_jsonl(data, pairs)
            target = cdir / rel

            if rel.as_posix() == "history.jsonl" and target.exists():
                existing = target.read_bytes()
                have = set(existing.splitlines())
                new = [ln for ln in data.splitlines() if ln.strip() and ln not in have]
                stats["history_lines_added"] += len(new)
                if new and not dry_run:
                    with target.open("ab") as fh:
                        if existing and not existing.endswith(b"\n"):
                            fh.write(b"\n")
                        fh.write(b"\n".join(new) + b"\n")
                continue
            if target.exists():
                if target.read_bytes() == data:
                    stats["same"] += 1
                    continue
                if not overwrite:
                    stats["kept_existing"] += 1
                    continue
            stats["written"] += 1
            if not dry_run:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)

        if "claude.json" in zf.namelist():
            saved = json.loads(zf.read("claude.json"))
            stats["claude_json"] = _merge_claude_json(saved, pairs, dry_run)

    if not dry_run:
        stats["protect"] = protect(cdir)
    return stats


def _merge_claude_json(saved: dict, pairs: list[tuple[str, str]], dry_run: bool) -> dict:
    path = claude_json_path()
    current = {}
    if path.exists():
        try:
            current = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            return {"error": f"{path} is not valid JSON; skipped merge"}
    added_projects = 0
    projects = current.setdefault("projects", {})
    for key, val in (saved.get("projects") or {}).items():
        nk = remap_path(key, pairs)
        if nk not in projects:
            projects[nk] = val
            added_projects += 1
    added_mcp = 0
    servers = current.setdefault("mcpServers", {})
    for k, v in (saved.get("mcpServers") or {}).items():
        if k not in servers:
            servers[k] = v
            added_mcp += 1
    if not dry_run and (added_projects or added_mcp):
        if path.exists():
            shutil.copy2(path, path.with_name(f".claude.json.bak-{now_stamp()}"))
        path.write_text(json.dumps(current, indent=2), encoding="utf-8")
    return {"projects_added": added_projects, "mcp_servers_added": added_mcp,
            "note": "MCP secrets were removed in the backup; re-enter them where shown as <removed>."
            if added_mcp else ""}
