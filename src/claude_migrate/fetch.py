"""Download every file listed in a split-export manifest.

claude.ai export links only work in a browser signed in to the account, so
this opens each link in your default browser (where you are signed in), one
at a time, and waits until the zip lands in your Downloads folder before
opening the next. Links can stop working after one use, so it never opens a
link whose file is already downloaded and valid.
"""
from __future__ import annotations

import json
import time
import webbrowser
import zipfile
from pathlib import Path


def default_downloads() -> Path:
    return Path.home() / "Downloads"


def _find(downloads: Path, filename: str, since: float) -> Path | None:
    stem, suf = filename.rsplit(".", 1) if "." in filename else (filename, "")
    cands = [downloads / filename] + sorted(downloads.glob(f"{stem} (*).{suf}"))
    for p in cands:
        if p.exists() and p.stat().st_mtime >= since - 5 and zipfile.is_zipfile(p):
            return p
    return None


def _valid(p: Path) -> bool:
    try:
        with zipfile.ZipFile(p) as zf:
            return zf.testzip() is None
    except (zipfile.BadZipFile, OSError):
        return False


def fetch(manifest: str | Path, downloads: str | Path | None = None, timeout: int = 600,
          dest: str | Path | None = None, log=print) -> Path:
    mpath = Path(manifest).expanduser()
    data = json.loads(mpath.read_text(encoding="utf-8"))
    files = data.get("data_files") or []
    if not files:
        raise SystemExit("This manifest lists no data files.")
    dl = Path(downloads).expanduser() if downloads else default_downloads()
    created = data.get("created_at", "")
    out = Path(dest).expanduser() if dest else mpath.parent / f"claude-export-{created[:10] or 'files'}"
    out.mkdir(parents=True, exist_ok=True)

    for f in files:
        name = f["filename"]
        target = out / name
        if target.exists() and _valid(target):
            log(f"have   {name}")
            continue
        existing = dl / name
        if existing.exists() and _valid(existing) and existing.stat().st_mtime >= mpath.stat().st_mtime - 3600:
            target.write_bytes(existing.read_bytes())
            log(f"found  {name} in {dl}")
            continue
        log(f"open   {name} — your browser will download it…")
        start = time.time()
        webbrowser.open(f["export_url"])
        found = None
        while time.time() - start < timeout:
            found = _find(dl, name, start)
            if found:
                size = -1
                # Wait until the size stops changing (download finished).
                while size != found.stat().st_size:
                    size = found.stat().st_size
                    time.sleep(2)
                if _valid(found):
                    break
                found = None
            time.sleep(2)
        if not found:
            raise SystemExit(f"Timed out waiting for {name} in {dl}. If the link has expired, "
                             "start a new export in Settings → Privacy.")
        target.write_bytes(found.read_bytes())
        log(f"got    {name} ({found.stat().st_size / 1e6:.1f} MB)")
    (out / mpath.name).write_text(mpath.read_text(encoding="utf-8"), encoding="utf-8")
    return out
