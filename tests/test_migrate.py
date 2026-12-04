import json
import zipfile

import pytest

from claude_migrate import claudecode as cc
from claude_migrate.archive import write_archive
from claude_migrate.export import load_export
from claude_migrate.kit import insert_summary, select_chats, write_kit
from claude_migrate.packs import redact, write_packs
from claude_migrate.viewer import build_html

from make_fixture import FAKE_ENV, FAKE_KEY, FAKE_SECRET, write_legacy, write_split


@pytest.fixture(params=["split", "legacy", "manifest"])
def export(request, tmp_path):
    if request.param == "split":
        return load_export(write_split(tmp_path / "exp"))
    if request.param == "legacy":
        return load_export(write_legacy(tmp_path / "exp.zip"))
    write_split(tmp_path / "exp")
    return load_export(tmp_path / "exp" / "manifest-test.json")


def test_loads_both_formats(export):
    assert len(export.conversations) == 4
    assert [p.name for p in export.projects] == ["Poetry"]
    assert export.projects[0].memory == "Rhymes matter."
    assert any(f["path"] == "/profile.md" for f in export.memory_files)


def test_main_branch_only(export):
    haiku = next(c for c in export.conversations if c.title == "Haiku")
    texts = [b["text"] for m in haiku.messages for b in m.blocks if b["kind"] == "text"]
    assert "OLD BRANCH answer" not in texts
    assert texts[0].startswith("Edited")


def test_archive_and_viewer(export, tmp_path):
    r = write_archive(export, tmp_path / "a")
    assert r["chats"] == 4
    assert (tmp_path / "a" / "projects" / "poetry" / "INSTRUCTIONS.md").read_text().strip() == "Always rhyme."
    html = build_html(export)
    assert "</script> in text" not in html  # escaped inside the data tag
    assert html.count("</script>") == 3


def test_redaction():
    out = redact(f"Key {FAKE_KEY}\nSecret {FAKE_SECRET} EXAMPLE_API_KEY_ID={FAKE_ENV} "
                 '{"api_key": "abcdefghijklmnopqrstuv"} keyboard monkey tokenizer_config.json')
    for s in (FAKE_KEY, FAKE_SECRET, FAKE_ENV, "abcdefghijklmnopqrstuv"):
        assert s not in out
    assert "keyboard monkey tokenizer_config.json" in out


def test_kit(export, tmp_path):
    chats = select_chats(export, last=20)
    assert "" not in [c.name for c in chats]  # empty chat skipped
    plan = write_kit(export, chats, tmp_path / "kit", chat_projects={"c-branch": "Poetry"}, budget=20_000)
    kit = tmp_path / "kit"
    by_title = {c["title"]: c for c in plan["chats"]}
    assert by_title["Haiku"]["project"] == "Poetry"
    long = by_title["Long chat"]
    assert long["abridged"] and long["needs_summary"]
    text = (kit / long["handoff_file"]).read_text()
    assert "FINAL MESSAGE where we stopped" in text and "omitted" in text
    secret = (kit / by_title["Trading bot"]["handoff_file"]).read_text()
    assert FAKE_KEY not in secret and FAKE_SECRET not in secret and FAKE_ENV not in secret
    assert "Rhymes matter." in (kit / "projects/poetry/knowledge/PROJECT_MEMORY.md").read_text()
    mem = (kit / "memory/MEMORY_IMPORT.md").read_text()
    assert "/profile.md" in mem and "/projects/p-1/" not in mem
    # A summary survives rebuilding the kit.
    insert_summary(kit, long["order"], "### Goal\nTest goal")
    plan2 = write_kit(export, chats, kit, budget=20_000)
    l2 = next(c for c in plan2["chats"] if c["title"] == "Long chat")
    assert l2["summarised"] and "Test goal" in (kit / l2["handoff_file"]).read_text()


def test_packs(export, tmp_path):
    m = write_packs(export, tmp_path / "packs")
    names = [p["name"] for p in m["projects"]]
    assert "Poetry" in names and "Old account archive" in names


def test_claude_code_backup_restore(tmp_path, monkeypatch):
    home_a = tmp_path / "a"
    cdir = home_a / ".claude"
    proj = cdir / "projects" / cc.encode_project_path("/home/alice/work/app")
    proj.mkdir(parents=True)
    (proj / "s1.jsonl").write_text(json.dumps({"cwd": "/home/alice/work/app", "message": "hi /home/alice/x"}) + "\n")
    (cdir / ".credentials.json").write_text('{"token": "not-a-real-token"}')
    (cdir / "history.jsonl").write_text(json.dumps({"display": "x", "project": "/home/alice/work/app"}) + "\n")
    (home_a / ".claude.json").write_text(json.dumps({
        "oauthAccount": {"email": "a@example.com"},
        "projects": {"/home/alice/work/app": {"allowedTools": []}},
        "mcpServers": {"s": {"env": {"API_TOKEN": "not-real"}}}}))
    monkeypatch.setenv("HOME", str(home_a))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    r = cc.backup(tmp_path / "b.zip", cdir=cdir)
    assert r["sessions"] == 1 and ".credentials.json" in r["skipped"]
    with zipfile.ZipFile(tmp_path / "b.zip") as z:
        assert not any("credentials" in n for n in z.namelist())
        cj = json.loads(z.read("claude.json"))
        assert "oauthAccount" not in cj and cj["mcpServers"]["s"]["env"]["API_TOKEN"] == "<removed>"

    home_b = tmp_path / "b"
    home_b.mkdir()
    monkeypatch.setenv("HOME", str(home_b))
    target = home_b / ".claude"
    cc.restore(tmp_path / "b.zip", maps=["/home/alice=/home/bob"], cdir=target, log=lambda *a: None)
    new = target / "projects" / cc.encode_project_path("/home/bob/work/app") / "s1.jsonl"
    line = json.loads(new.read_text())
    assert line["cwd"] == "/home/bob/work/app"
    assert line["message"] == "hi /home/alice/x"  # message content untouched
    assert json.loads((target / "history.jsonl").read_text())["project"] == "/home/bob/work/app"
    assert json.loads((target / "settings.json").read_text())["cleanupPeriodDays"] == 99999
    assert "/home/bob/work/app" in json.loads((home_b / ".claude.json").read_text())["projects"]


def test_remap_whole_components():
    m = cc.parse_maps(["/home/krish=/home/k2"])
    assert cc.remap_path("/home/krishna/x", m) == "/home/krishna/x"
    assert cc.remap_path("/home/krish/x", m) == "/home/k2/x"
    assert cc.remap_path(r"C:\Users\a\p", cc.parse_maps([r"C:\Users\a=/home/a"])) == "/home/a/p"


def test_protect_keeps_other_settings(tmp_path):
    (tmp_path / "settings.json").write_text('{"model": "opus"}')
    r = cc.protect(tmp_path)
    data = json.loads((tmp_path / "settings.json").read_text())
    assert data == {"model": "opus", "cleanupPeriodDays": 99999} and r["backup"]


def test_exclusion_and_memory_filter(export, tmp_path):
    chats = select_chats(export, exclude_pattern=r"haiku|snow")
    assert "Haiku" not in [c.title for c in chats]
    chats = select_chats(export, exclude=["Trading bot"])
    assert "Trading bot" not in [c.title for c in chats]
    write_kit(export, chats, tmp_path / "kit", memory_exclude=r"Name: Test")
    mem = tmp_path / "kit" / "memory" / "MEMORY_IMPORT.md"
    assert not mem.exists() or "Name: Test" not in mem.read_text()


def test_compact_handoff_uses_summary_and_tail(export, tmp_path):
    chats = select_chats(export)
    kit = tmp_path / "kit"
    plan = write_kit(export, chats, kit, budget=20_000)
    long = next(c for c in plan["chats"] if c["title"] == "Long chat")
    insert_summary(kit, long["order"], "### Goal\nTest goal")
    plan2 = write_kit(export, chats, kit, budget=20_000, compact=True, tail_chars=3000)
    l2 = next(c for c in plan2["chats"] if c["title"] == "Long chat")
    text = (kit / l2["handoff_file"]).read_text()
    assert "Test goal" in text and "FINAL MESSAGE where we stopped" in text
    assert len(text) < 8000
