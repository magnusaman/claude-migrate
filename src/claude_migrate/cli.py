"""claude-migrate: move your Claude chats, projects, memory and Claude Code history
from one account to another, as far as Claude allows."""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path

from . import __version__
from .archive import write_archive
from .claudecode import backup, claude_dir, list_history, protect, restore
from .export import load_export
from .fetch import fetch
from .kit import insert_summary, pick_interactive, select_chats, summarise_with_api, write_kit
from .memory import write_memory
from .packs import DEFAULT_MODEL, condense_with_api, write_packs
from .viewer import write_html


def _out(path: str | None, default: str) -> Path:
    return Path(path or default).expanduser()


def cmd_all(a):
    exp = load_export(a.export)
    out = _out(a.out, "claude-migration")
    print(f"Loaded {len(exp.conversations)} chats and {len(exp.projects)} projects.")
    r = write_archive(exp, out / "archive", include_thinking=not a.no_thinking)
    print(f"Archive:  {r['chats']} chats as Markdown in {out / 'archive'}")
    html = write_html(out / "archive.html", exp, include_thinking=not a.no_thinking)
    print(f"Viewer:   {html}  (open in any browser)")
    m = write_packs(exp, out / "packs", part_chars=a.part_chars, max_words=a.max_words)
    print(f"Packs:    {len(m['projects'])} project packs in {out / 'packs'}")
    mem = write_memory(exp, out / "memory", a.extra_memory or [])
    print(f"Memory:   {'MEMORY_IMPORT.md written' if mem['memory_import'] else 'nothing in export yet'}"
          f" — run memory/ASK_OLD_CLAUDE.md in the old account too")
    if a.api:
        condense_with_api(out / "packs", model=a.model, max_words=a.max_words)
    print("\nNext: see the README section 'Moving into the new account'.")


def cmd_archive(a):
    exp = load_export(a.export)
    out = _out(a.out, "claude-archive")
    r = write_archive(exp, out, include_thinking=not a.no_thinking)
    write_html(out / "archive.html", exp, include_thinking=not a.no_thinking)
    print(f"Wrote {r['chats']} chats and {r['projects']} projects to {out} (open archive.html)")


def cmd_viewer(a):
    exp = load_export(a.export) if a.export else None
    p = write_html(_out(a.out, "archive.html" if exp else "claude-viewer.html"), exp)
    print(f"Wrote {p}" + ("" if exp else " (blank: drop an export onto it)"))


def cmd_packs(a):
    exp = load_export(a.export)
    out = _out(a.out, "packs")
    m = write_packs(exp, out, part_chars=a.part_chars, max_words=a.max_words)
    for p in m["projects"]:
        print(f"  {p['name']}: {p['chat_count']} chats, {len(p['transcript_parts'])} parts, {len(p['docs'])} docs")
    if a.api:
        condense_with_api(out, model=a.model, max_words=a.max_words)


def cmd_condense(a):
    condense_with_api(a.packs, model=a.model, max_words=a.max_words, only=a.only, overwrite=a.overwrite)


def cmd_memory(a):
    exp = load_export(a.export) if a.export else None
    r = write_memory(exp, _out(a.out, "memory"), a.extra or [])
    print(json.dumps(r, indent=2))


def cmd_cc_list(a):
    hist = list_history()
    if not hist:
        print(f"No Claude Code sessions under {claude_dir() / 'projects'}")
        return
    total = 0
    for h in sorted(hist, key=lambda h: h.last_modified, reverse=True):
        when = _dt.datetime.fromtimestamp(h.last_modified).strftime("%Y-%m-%d") if h.last_modified else "?"
        print(f"{when}  {h.sessions:4d} sessions  {h.bytes / 1e6:7.1f} MB  {h.cwd or h.folder}")
        total += h.sessions
    print(f"\n{total} sessions in {len(hist)} projects.")


def cmd_cc_protect(a):
    r = protect(days=a.days)
    print(f"cleanupPeriodDays: {r['before']} -> {r['after']} in {r['settings']}")


def cmd_cc_backup(a):
    r = backup(a.out, include_claude_json=not a.no_claude_json)
    print(f"Backed up {r['sessions']} sessions in {r['projects']} projects ({r['files']} files, "
          f"{r['size_mb']} MB) to {r['backup']}")
    if r["skipped"]:
        print("Not included (credentials or unreadable): " + ", ".join(r["skipped"]))


def cmd_cc_restore(a):
    r = restore(a.backup, maps=a.map or [], dry_run=a.dry_run, overwrite=a.overwrite)
    print(json.dumps(r, indent=2))
    if a.dry_run:
        print("Dry run: nothing was written.")


def _load_assign(path):
    if not path:
        return {}
    data = json.loads(Path(path).expanduser().read_text(encoding="utf-8"))
    return {str(k): str(v) for k, v in data.items()}


def cmd_kit(a):
    exp = load_export(a.export)
    if a.pick:
        chats = pick_interactive(exp, a.last)
    else:
        ids = a.ids or []
        if a.ids_file:
            for line in Path(a.ids_file).expanduser().read_text(encoding="utf-8").splitlines():
                line = line.split("#", 1)[0].strip()
                if line:
                    ids.append(line)
        chats = select_chats(exp, last=a.last, ids=ids or None,
                             exclude=a.exclude, exclude_pattern=a.exclude_pattern)
    extra = [Path(p).expanduser().read_text(encoding="utf-8") for p in (a.extra_memory or [])]
    out = _out(a.out, "restore-kit")
    plan = write_kit(exp, chats, out, chat_projects=_load_assign(a.assign), budget=a.budget,
                     extra_memory=extra, memory_exclude=a.memory_exclude,
                     compact=a.compact, tail_chars=a.tail_chars)
    print(f"Restore kit in {out}: {len(plan['projects'])} projects, {len(plan['chats'])} chats"
          + (", memory" if plan["memory"] else "") + (f", {len(plan['routines'])} scheduled tasks" if plan["routines"] else ""))
    for c in plan["chats"]:
        print(f"  {c['order']:2d}. {c['title']}" + (f"  [{c['project']}]" if c["project"] else "")
              + ("  (abridged)" if c["abridged"] else ""))
    if a.api:
        summarise_with_api(out, model=a.model)
    else:
        print("\nNext: add summaries (claude-migrate kit-summary, or --api), then follow RESTORE_PLAN.md "
              "or ask Claude with the restore skill to do it.")


def cmd_kit_summary(a):
    text = Path(a.file).expanduser().read_text(encoding="utf-8") if a.file != "-" else sys.stdin.read()
    print(f"Updated {insert_summary(a.kit, a.order, text)}")


def cmd_fetch(a):
    folder = fetch(a.manifest, downloads=a.downloads, timeout=a.timeout)
    print(f"All export files are in {folder}")
    if a.then_kit:
        a.export = str(folder)
        a.out = a.out or str(folder.parent / "restore-kit")
        cmd_kit(a)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="claude-migrate", description=__doc__)
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)

    def pack_opts(s):
        s.add_argument("--part-chars", type=int, default=150_000, help="max characters per transcript part")
        s.add_argument("--max-words", type=int, default=3000, help="target length of each condensed history")
        s.add_argument("--api", action="store_true", help="condense with the Anthropic API (needs ANTHROPIC_API_KEY)")
        s.add_argument("--model", default=DEFAULT_MODEL)

    s = sub.add_parser("all", help="archive + viewer + packs + memory in one go")
    s.add_argument("export", help="export .zip, unzipped folder, or conversations.json")
    s.add_argument("-o", "--out", help="output folder (default: claude-migration)")
    s.add_argument("--extra-memory", nargs="*", help="files with memory written out by the old Claude")
    s.add_argument("--no-thinking", action="store_true", help="leave Claude's thinking out of the archive")
    pack_opts(s)
    s.set_defaults(func=cmd_all)

    s = sub.add_parser("archive", help="Markdown archive + archive.html")
    s.add_argument("export")
    s.add_argument("-o", "--out")
    s.add_argument("--no-thinking", action="store_true")
    s.set_defaults(func=cmd_archive)

    s = sub.add_parser("viewer", help="write the HTML viewer (blank, or with an export embedded)")
    s.add_argument("export", nargs="?")
    s.add_argument("-o", "--out")
    s.set_defaults(func=cmd_viewer)

    s = sub.add_parser("packs", help="upload-ready context packs for the new account")
    s.add_argument("export")
    s.add_argument("-o", "--out")
    pack_opts(s)
    s.set_defaults(func=cmd_packs)

    s = sub.add_parser("condense", help="write HISTORY_CONDENSED.md for packs using the API")
    s.add_argument("packs", help="packs folder (contains manifest.json)")
    s.add_argument("--model", default=DEFAULT_MODEL)
    s.add_argument("--max-words", type=int, default=3000)
    s.add_argument("--only", nargs="*", help="pack folder or project names to condense")
    s.add_argument("--overwrite", action="store_true")
    s.set_defaults(func=cmd_condense)

    s = sub.add_parser("memory", help="build MEMORY_IMPORT.md for the new account")
    s.add_argument("export", nargs="?")
    s.add_argument("-o", "--out")
    s.add_argument("--extra", nargs="*", help="files with memory written out by the old Claude")
    s.set_defaults(func=cmd_memory)

    def kit_opts(s):
        s.add_argument("-o", "--out", help="kit folder (default: restore-kit)")
        s.add_argument("--last", type=int, default=20, help="restore the N most recent chats (default 20)")
        s.add_argument("--pick", action="store_true", help="choose chats from a numbered list")
        s.add_argument("--ids", nargs="*", help="chat UUIDs, 8-char prefixes or exact titles")
        s.add_argument("--ids-file", help="file with one chat id per line (e.g. from the viewer)")
        s.add_argument("--assign", help="JSON {chat_uuid: project_name} for chats that belong in a project")
        s.add_argument("--budget", type=int, default=120_000, help="max transcript characters per handoff")
        s.add_argument("--exclude", nargs="*", help="chat ids, 8-char prefixes or exact titles to leave out")
        s.add_argument("--exclude-pattern", help="regex: leave out chats whose title or text matches "
                                                  "(e.g. a friend's name on a shared account)")
        s.add_argument("--memory-exclude", help="regex: leave out memory files whose path or text matches")
        s.add_argument("--compact", action="store_true",
                       help="summarised chats get summary + last messages only (cheaper on Free/Pro limits)")
        s.add_argument("--tail-chars", type=int, default=6000, help="size of the tail in --compact mode")
        s.add_argument("--extra-memory", nargs="*", help="files with memory written out by the old Claude")
        s.add_argument("--api", action="store_true", help="write handoff summaries with the Anthropic API")
        s.add_argument("--model", default=DEFAULT_MODEL)

    s = sub.add_parser("kit", help="restore kit: handoffs for chosen chats + all projects + memory")
    s.add_argument("export", help="export folder, zip, or the manifest-*.json next to the downloaded zips")
    kit_opts(s)
    s.set_defaults(func=cmd_kit)

    s = sub.add_parser("kit-summary", help="insert a handoff summary into one chat of a kit")
    s.add_argument("kit")
    s.add_argument("order", type=int, help="chat number from RESTORE_PLAN.md")
    s.add_argument("file", help="Markdown file with the summary, or - for stdin")
    s.set_defaults(func=cmd_kit_summary)

    s = sub.add_parser("fetch", help="download every zip listed in an export manifest via your browser")
    s.add_argument("manifest")
    s.add_argument("--downloads", help="your browser's download folder (default ~/Downloads)")
    s.add_argument("--timeout", type=int, default=600, help="seconds to wait per file")
    s.add_argument("--then-kit", action="store_true", help="build the restore kit straight after")
    kit_opts(s)
    s.set_defaults(func=cmd_fetch)

    cc = sub.add_parser("cc", help="Claude Code local history").add_subparsers(dest="cc_cmd", required=True)
    s = cc.add_parser("list", help="list projects with saved sessions")
    s.set_defaults(func=cmd_cc_list)
    s = cc.add_parser("protect", help="stop the 30-day auto-delete of transcripts")
    s.add_argument("--days", type=int, default=99999)
    s.set_defaults(func=cmd_cc_protect)
    s = cc.add_parser("backup", help="zip ~/.claude (without credentials) and ~/.claude.json")
    s.add_argument("-o", "--out", help="zip path")
    s.add_argument("--no-claude-json", action="store_true")
    s.set_defaults(func=cmd_cc_backup)
    s = cc.add_parser("restore", help="restore a backup, rewriting project paths if needed")
    s.add_argument("backup")
    s.add_argument("--map", action="append", metavar="OLD=NEW",
                   help="path prefix rewrite, e.g. --map /home/old=/home/new (repeatable)")
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("--overwrite", action="store_true", help="replace files that already exist and differ")
    s.set_defaults(func=cmd_cc_restore)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        args.func(args)
    except FileNotFoundError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
