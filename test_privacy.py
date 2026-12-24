from unittest import TestCase
from unittest.mock import patch
import test_archive
import sam


class Privacy(TestCase):
    setUp = test_archive.Tests.setUp
    write = test_archive.Tests.write
    scan = test_archive.Tests.scan
    # Reuse the synthetic Codex fixture without reading any user sessions.
    question = ("user", "Как настроить PostgreSQL?")
    reply = ("assistant", "MARKER")

    def notes(self):
        return list(self.root.rglob("*.md"))

    def test_opt_out(self):
        self.write(("user", "Не сохраняй этот чат"), self.question, self.reply)
        self.assertFalse(self.scan())
        self.path = self.home / "archived_sessions" / "new.jsonl"
        self.path.parent.mkdir()
        self.write(self.question, self.reply)
        self.assertFalse(self.scan())
        self.assertFalse(self.notes())
        self.assertFalse(list((self.runtime / "recent").glob("*.json")))

    def test_late_opt_out(self):
        self.write(self.question, self.reply)
        self.scan()
        self.write(self.question, self.reply, ("user", "Не сохраняй эту переписку!"),
                   ("assistant", "LATER"))
        self.assertFalse(self.scan())
        self.assertFalse(list((self.runtime / "recent").glob("*.json")))
        self.assertNotIn(b"LATER", self.notes()[0].read_bytes())

    def test_uri(self):
        self.write(("user", "Как настроить postgresql://demo:MARKER%40xx@db.invalid/db"),
                   ("assistant", "rediss://demo:MARKER@host"))
        self.assertFalse(self.scan())
        self.assertTrue(self.notes())
        for folder in (self.root, self.runtime):
            for f in folder.rglob("*"):
                if f.is_file():
                    self.assertNotIn("MARKER", f.name)
                    self.assertNotIn(b"MARKER", f.read_bytes())

    def test_split(self):
        self.write(self.question, self.reply, ("user", "Купи молоко"), ("assistant", "OTHER"))
        self.assertFalse(self.scan())
        self.assertNotIn(b"OTHER", self.notes()[0].read_bytes())

    def test_deletion(self):
        self.write(self.question, self.reply)
        self.scan()
        self.notes()[0].unlink()
        self.write(self.question, self.reply, ("assistant", "AFTER"))
        self.assertFalse(self.scan())
        self.assertFalse(self.notes())

    def test_forget(self):
        self.write(self.question, self.reply)
        self.scan()
        self.write(self.question, self.reply, ("assistant", "AFTER"))
        self.scan()
        self.assertTrue(list((self.runtime/"versions").rglob("*.md")))
        for _ in range(2):
            self.assertEqual(sam.forget(self.meta["id"], self.root, self.runtime), 0)
        self.write(self.question, self.reply, ("assistant", "NEVER AGAIN"))
        self.assertFalse(self.scan())
        self.assertFalse(self.notes())
        self.assertFalse(list((self.runtime/"versions").rglob("*.md")))
        self.assertFalse(list((self.runtime/"recent").glob("*.json")))
        self.assertTrue(self.path.exists())
        self.assertTrue((self.runtime/"refresh-qmd").exists())

    def test_forget_manual(self):
        self.write(self.question, self.reply)
        self.scan()
        note = self.notes()[0]
        note.write_text("manual")
        self.assertEqual(sam.forget(self.meta["id"], self.root, self.runtime), 1)
        self.assertEqual(note.read_text(), "manual")

    def test_partial_commit(self):
        self.write(self.question, self.reply)
        original = sam.write_json
        def fail(path, data):
            if path.parent.name == "published":
                raise OSError()
            original(path, data)
        with patch.object(sam, "write_json", fail):
            self.assertTrue(self.scan())
        self.assertFalse(self.scan())
        self.write(self.question, self.reply, ("assistant", "NEXT"))
        self.assertFalse(self.scan())
        self.assertIn(b"NEXT", self.notes()[0].read_bytes())

    def test_forget_rejects_escape(self):
        thread = self.meta["id"]
        outside = self.root / "author.md"
        sam.atomic(outside, f"thread_id: {thread}".encode())
        digest = sam.hashlib.sha256(outside.read_bytes()).hexdigest()
        sam.write_json(self.runtime / "published" / (thread + ".json"),
                       {"history/topics/../../author.md": digest})
        with self.assertRaises(ValueError):
            sam.forget(thread, self.root, self.runtime)
        self.assertTrue(outside.exists())

    def test_failure_leaves_refresh_pending(self):
        self.write(self.question, self.reply)
        calls = []
        def refresh(path):
            calls.append(path)
            if len(calls) == 1:
                raise OSError()
        with self.assertRaises(OSError):
            sam.run(self.root, self.runtime, self.home, refresh=refresh)
        self.assertTrue((self.runtime / "refresh-qmd").exists())
        self.assertFalse(sam.run(self.root, self.runtime, self.home, refresh=refresh))
        self.assertFalse((self.runtime / "refresh-qmd").exists())
        self.assertEqual(len(calls), 2)
