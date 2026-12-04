"""Build small fake exports in both formats for tests. All keys here are fake."""
import json
import zipfile
from pathlib import Path

FAKE_KEY = "PKFAKEFAKEFAKEFAKE0001"
FAKE_SECRET = "fakeSecretValue0123456789abcdefghij"
FAKE_ENV = "PKFAKEENVVALUE00000002"


def conv(uuid, name, updated, msgs, project=None):
    c = {"uuid": uuid, "name": name, "summary": "", "created_at": updated, "updated_at": updated,
         "account": {"uuid": "acct"}, "chat_messages": msgs}
    if project:
        c["project_uuid"] = project
    return c


def msg(uuid, sender, text, t, parent=None, extra=None):
    content = [{"type": "text", "text": text}] + (extra or [])
    return {"uuid": uuid, "text": "", "content": content, "sender": sender, "created_at": t,
            "updated_at": t, "attachments": [], "files": [], "parent_message_uuid": parent}


def conversations():
    branchy = [
        msg("m1", "human", "Write a haiku about rain", "2026-01-01T00:00:01Z", "root"),
        msg("m2", "assistant", "OLD BRANCH answer", "2026-01-01T00:00:02Z", "m1"),
        msg("m3", "human", "Edited: write a haiku about snow", "2026-01-01T00:00:03Z", "root"),
        msg("m4", "assistant", "Snow falls softly down", "2026-01-01T00:00:04Z", "m3",
            extra=[{"type": "thinking", "thinking": "private reasoning"},
                   {"type": "tool_use", "name": "web_search", "input": {"query": "snow"}},
                   {"type": "tool_result", "name": "web_search", "content": [{"type": "text", "text": "result text"}]}]),
    ]
    secret = [msg("s1", "human", f"Key {FAKE_KEY}\nSecret {FAKE_SECRET} and EXAMPLE_API_KEY_ID={FAKE_ENV}",
                  "2026-02-01T00:00:01Z"),
              msg("s2", "assistant", "Saved. Watch out for </script> in text.", "2026-02-01T00:00:02Z")]
    long = []
    for i in range(200):
        long.append(msg(f"l{i}", "human" if i % 2 == 0 else "assistant", f"message {i} " + "x" * 900,
                        f"2026-03-01T00:{i // 60:02d}:{i % 60:02d}Z"))
    long[-1]["content"][0]["text"] = "FINAL MESSAGE where we stopped"
    return [
        conv("c-branch-0001", "Haiku", "2026-01-01T00:00:04Z", branchy, project="p-1"),
        conv("c-secret-0002", "Trading bot", "2026-02-01T00:00:02Z", secret),
        conv("c-long-00003", "Long chat", "2026-03-01T00:03:19Z", long),
        conv("c-empty-0004", "", "2026-03-02T00:00:00Z",
             [msg("e1", "human", "", "2026-03-02T00:00:00Z")]),
    ]


PROJECT = {"uuid": "p-1", "name": "Poetry", "description": "Poems", "is_private": True,
           "is_starter_project": False, "prompt_template": "Always rhyme.", "created_at": "2026-01-01",
           "updated_at": "2026-01-01", "creator": {}, "docs": [{"uuid": "d1", "filename": "claude/style.md",
                                                                 "content": "Short lines.", "created_at": ""}]}

MEMORY = {"conversations_memory": "User likes haiku.", "project_memories": {"p-1": "Rhymes matter."},
          "memory_files": [{"path": "/profile.md", "content": "- [stated] Name: Test", "updated_at": ""},
                           {"path": "/projects/p-1/overview.md", "content": "- poetry project", "updated_at": ""}],
          "account_uuid": "acct"}


def write_split(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(folder / "conversations-000.zip", "w") as z:
        z.writestr("conversations.json", json.dumps(conversations()))
    with zipfile.ZipFile(folder / "projects-000.zip", "w") as z:
        z.writestr("projects/p-1.json", json.dumps(PROJECT))
    with zipfile.ZipFile(folder / "memories-000.zip", "w") as z:
        z.writestr("memories/acct.json", json.dumps(MEMORY))
    with zipfile.ZipFile(folder / "claude_code_cloud-000.zip", "w") as z:
        z.writestr("claude_code_cloud/routines.json", json.dumps({"claude_code_cloud": [
            {"name": "Nightly check", "prompt": "check the log", "enabled": False,
             "schedule": {"cron": None, "run_once_at": "2026-11-14T21:59:00Z"}}]}))
    (folder / "manifest-test.json").write_text(json.dumps({"data_files": [{"filename": "conversations-000.zip",
                                                                            "export_url": "https://example.invalid"}]}))
    return folder


def write_legacy(path: Path) -> Path:
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("conversations.json", json.dumps(conversations()))
        z.writestr("projects.json", json.dumps([PROJECT]))
        z.writestr("memories.json", json.dumps([MEMORY]))
        z.writestr("users.json", json.dumps([{"full_name": "Test User"}]))
    return path
