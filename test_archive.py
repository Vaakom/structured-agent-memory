import json
import pathlib
import tempfile
import unittest

import sam as a


class Tests(unittest.TestCase):
    def test_layout(self):
        self.assertEqual(a.layout("{jhjij/ Ltkfq"), "Хорошо. Делай")
        self.assertEqual(
            a.layout("Rjulf fh[bdfnjh ,eltn gbcfnm yf lbcr,"),
            "Когда архиватор будет писать на диск,",
        )
        for text in ["git status", "python test.py", "C:/Tools/test", "Hello world"]:
            self.assertEqual(a.layout(text), text)

    def test_secrets(self):
        for t in [
            "password=VerySecret123",
            "пароль: VerySecret123",
            "api_key='VerySecret123'",
            "Bearer VerySecret123",
            "https://user:VerySecret123@host",
            "https://host/?token=VerySecret123",
        ]:
            self.assertNotIn("VerySecret123", a.redact(t))

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = pathlib.Path(temp.name)
        self.root = base / "vault"
        self.runtime = base / "runtime"
        self.home = base / "codex"
        self.path = self.home / "sessions" / "rollout.jsonl"
        self.path.parent.mkdir(parents=True)
        self.now = a.d.datetime.now(a.d.timezone.utc)
        self.meta = {
            "id": "11111111-1111-4111-8111-111111111111",
            "cwd": str(self.root),
            "originator": "obsidian_codex_panel",
            "timestamp": self.now.isoformat(),
        }

    def write(self, *pairs):
        rows = [{"type": "session_meta", "payload": self.meta}]
        for role, text, *phase in pairs:
            rows.append(
                {
                    "type": "response_item",
                    "timestamp": self.now.isoformat(),
                    "payload": {
                        "type": "message",
                        "role": role,
                        "content": [
                            {
                                "type": "output_text"
                                if role == "assistant"
                                else "input_text",
                                "text": text,
                            }
                        ],
                        "phase": phase[0] if phase else None,
                    },
                }
            )
        self.path.write_text(
            "".join(json.dumps(x) + "\n" for x in rows), encoding="utf-8"
        )

    def scan(self):
        return a.Archiver(self.root, self.runtime, self.home).scan()

    def test_recovery(self):
        pairs = [
            ("user", "# AGENTS.md instructions\nHIDDEN_INSTRUCTIONS"),
            ("user", "Как исправить PostgreSQL password=VerySecret123"),
            ("assistant", "VISIBLE", "final_answer"),
            ("assistant", "HIDDEN", "commentary"),
            ("developer", "HIDDEN"),
        ]
        self.write(*pairs)
        self.assertFalse(self.scan())
        out = next(self.root.rglob("*.md"))
        text = out.read_text(encoding="utf-8")
        for bad in ["VerySecret123", "HIDDEN"]:
            self.assertNotIn(bad, text)
        self.assertIn("VISIBLE", text)
        before = out.stat().st_mtime_ns
        self.scan()
        self.assertEqual(before, out.stat().st_mtime_ns)
        with self.path.open("a") as f:
            f.write('{"type":')
        self.assertFalse(self.scan())
        self.assertEqual(text, out.read_text(encoding="utf-8"))
        self.write(*pairs, ("assistant", "RECOVERED"))
        self.assertFalse(self.scan())
        self.assertIn("RECOVERED", out.read_text(encoding="utf-8"))
        self.assertTrue(list((self.runtime / "versions").rglob("*.md")))
        with self.path.open("a") as f:
            f.write("broken\n")
        self.assertTrue(self.scan())
        self.assertIn("RECOVERED", out.read_text(encoding="utf-8"))
        out.write_text("manual")
        self.write(*pairs, ("assistant", "NEW"))
        self.assertTrue(self.scan())
        self.assertEqual(out.read_text(), "manual")

    def test_scope(self):
        for key, val in [
            ("cwd", "other"),
            ("source", {"subagent": {}}),
            ("originator", "other"),
        ]:
            self.meta[key] = val
            self.write(("user", "Как исправить ошибку"))
            self.assertIsNone(a.read(self.path, self.root))
            self.meta.update(
                cwd=str(self.root), source="vscode", originator="obsidian_codex_panel"
            )
        self.write(
            (
                "user",
                "The following is the Codex agent history added since your last approval assessment",
            )
        )
        self.assertIsNone(a.read(self.path, self.root))

    def test_topics_and_expiry(self):
        self.meta.update(cwd=str(self.root), originator="Codex Desktop")
        self.write(
            ("user", "PostgreSQL"),
            ("assistant", "Первый"),
            ("user", "Да"),
            ("assistant", "Принято"),
            ("user", "Проверка связи"),
            ("assistant", "Шум"),
            ("user", "История чатов"),
            ("assistant", "Второй"),
        )
        self.assertFalse(self.scan())
        notes = list(self.root.rglob("*.md"))
        self.assertEqual(len(notes), 2)
        text = "".join(p.read_text(encoding="utf-8") for p in notes)
        self.assertNotIn("Шум", text)
        self.assertIn("Да", text)
        spool = next((self.runtime / "recent").glob("*.json"))
        a.write_json(
            spool, [[(self.now - a.d.timedelta(days=31)).isoformat(), "user", "old"]]
        )
        self.assertFalse(self.scan())
        self.assertFalse(spool.exists())
        self.assertTrue(notes[0].exists())

    def test_synced_note_is_not_adopted(self):
        self.write(("user", "PostgreSQL"), ("assistant", "Первый"))
        self.assertFalse(self.scan())
        note = next(self.root.rglob("*.md"))
        original = note.read_bytes()
        self.runtime = self.runtime.parent / "second-machine"
        self.assertFalse(self.scan())
        self.write(
            ("user", "PostgreSQL"),
            ("assistant", "Первый"),
            ("user", "Да"),
            ("assistant", "Новый"),
            ("user", "История чатов"),
            ("assistant", "Второй"),
        )
        self.assertTrue(self.scan())
        self.assertEqual(original, note.read_bytes())
        self.assertEqual(len(list(self.root.rglob("*.md"))), 2)


if __name__ == "__main__":
    unittest.main()
