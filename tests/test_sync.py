import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from codex_obsidian_sync import Chat, load_db, load_index, sync

A = "11111111-1111-4111-8111-111111111111"
B = "22222222-2222-4222-8222-222222222222"
C = "33333333-3333-4333-8333-333333333333"


class SyncTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.vault = self.root / "vault"
        self.vault.mkdir()
        (self.vault / ".obsidian").mkdir()
        self.folder = self.vault / "Codex Chats"

    def test_new_chats_and_links_are_idempotent(self):
        chats = [Chat(A, "Example task", project="Demo"), Chat(B, "Another task", project="Demo")]
        self.assertEqual(sync(self.vault, chats)["added"], 2)
        before = {p.name: p.read_text(encoding="utf-8") for p in self.folder.glob("*.md")}
        self.assertEqual(len(before), 4)
        self.assertEqual(sync(self.vault, chats)["added"], 0)
        self.assertEqual(before, {p.name: p.read_text(encoding="utf-8") for p in self.folder.glob("*.md")})
        self.assertIn("Codex Chats/Project - Demo", before["Codex Chat Index.md"])

    def test_new_chat_after_first_run(self):
        sync(self.vault, [Chat(A, "First")])
        self.assertEqual(sync(self.vault, [Chat(A, "First"), Chat(B, "Next")])["added"], 1)

    def test_dry_run_does_not_write(self):
        self.assertEqual(sync(self.vault, [Chat(A, "Example")], dry_run=True)["would_add"], 1)
        self.assertFalse(self.folder.exists())

    def test_preserves_deleted_chat_note_and_user_edits(self):
        sync(self.vault, [Chat(A, "Example")])
        note = next(self.folder.glob(f"*{A}*.md"))
        with note.open("a", encoding="utf-8") as f:
            f.write("\nMy manual note.\n")
        before = note.read_bytes()
        sync(self.vault, [])
        self.assertEqual(note.read_bytes(), before)
        sync(self.vault, [Chat(A, "Renamed")])
        self.assertEqual(note.read_bytes(), before)
        self.assertEqual(len(list(self.folder.glob(f"*{A}*.md"))), 1)

    def test_hide_titles_does_not_copy_title_or_project(self):
        sync(self.vault, [Chat(A, "Sensitive task", project="Sensitive project")], hide_titles=True)
        all_text = "\n".join(p.read_text(encoding="utf-8") for p in self.folder.glob("*.md"))
        self.assertNotIn("Sensitive task", all_text)
        self.assertNotIn("Sensitive project", all_text)

    def test_refuses_unmanaged_index(self):
        self.folder.mkdir()
        index = self.folder / "Codex Chat Index.md"
        index.write_text("My own note", encoding="utf-8")
        with self.assertRaises(ValueError):
            sync(self.vault, [Chat(A, "Example")])
        self.assertEqual(index.read_text(encoding="utf-8"), "My own note")

    def test_filenames_and_probable_secrets_are_sanitized(self):
        sync(self.vault, [Chat(A, "../some [title] | fake@example.test")])
        note = next(self.folder.glob(f"*{A}*.md"))
        self.assertNotIn("fake@example.test", note.read_text(encoding="utf-8"))
        self.assertEqual(note.parent, self.folder)

    def test_index_uses_latest_name_and_skips_invalid_lines(self):
        index = self.root / "session_index.jsonl"
        index.write_text("\n".join([
            json.dumps({"id": A, "thread_name": "Old"}),
            json.dumps({"id": A, "thread_name": "New"}),
            json.dumps({"id": B, "thread_name": "Other"}),
            '{"unfinished":',
        ]), encoding="utf-8")
        chats = load_index(self.root)
        self.assertEqual({c.id: c.title for c in chats}, {A: "New", B: "Other"})

    def test_db_filters_archived_and_subagents(self):
        db = self.root / "state_5.sqlite"
        with closing(sqlite3.connect(db)) as conn, conn:
            conn.execute("CREATE TABLE threads(id,name,updated_at,cwd,archived,thread_source,created_at)")
            conn.executemany("INSERT INTO threads VALUES (?,?,?,?,?,?,?)", [
                (A, "Visible", 100, r"C:\Work\Demo", 0, "user", 90),
                (B, "Archived", 100, r"C:\Work\Demo", 1, "user", 90),
                (C, "Subagent", 100, r"C:\Work\Demo", 0, "subagent", 90),
            ])
        original = db.read_bytes()
        chats = load_db(self.root)
        self.assertEqual(len(chats), 1)
        self.assertEqual(chats[0].project, "Demo")
        self.assertEqual(db.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
