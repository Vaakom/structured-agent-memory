import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import memory as m


def block(uid="a", start="2026-01-01", value="Old", extra=""):
    return f"""
## {uid}
- key: storage
- kind: decision
- author: reviewer
- source: log/{uid}
- recorded: 2026-01-01
- from: {start}
- text: {value}
{extra}"""


class Memory(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        self.root, self.state = base / "vault", base / "local"
        self.folder = self.root / "records" / "demo"
        self.folder.mkdir(parents=True)
        self.file = self.folder / "db.md"
        self.write(block())
        self.at = "2026-05-01"

    def write(self, data):
        self.file.write_text("# SAM/1\n" + data, encoding="utf-8")

    def cli(self, *args, scope="demo"):
        argv = ["memory", "--root", str(self.root), "--state", str(self.state),
                "--scope", scope, "--at", self.at, *args]
        with patch("sys.argv", argv):
            return m.main()

    def approve(self, uid):
        review = self.cli("review", uid)
        self.cli("approve", uid, "--digest", review["digest"])

    def test_trust_and_scope(self):
        self.assertEqual(self.cli("search", "storage")["results"], [])
        self.approve("a")
        self.assertEqual(self.cli("search", "storage")["matched"], 1)
        other = self.folder.parent / "other"
        other.mkdir()
        (other / "db.md").write_bytes(self.file.read_bytes())
        self.assertEqual(self.cli("search", "storage", scope="other")["matched"], 0)
        self.write(block(value="Changed"))
        with self.assertRaises(ValueError):
            self.cli("search", "storage")

    def test_time_and_withdrawal(self):
        self.write(block() + block("b", "2026-06-01", "Next",
                                   "- replaces: a\n- until: 2026-08-01"))
        self.approve("a")
        self.approve("b")
        self.assertEqual(self.cli("search", "storage")["results"][0]["id"], "a")
        self.at = "2026-08-01"
        self.assertFalse(self.cli("search", "storage")["results"])
        self.at = "2026-06-01"
        self.assertEqual(self.cli("search", "storage")["results"][0]["id"], "b")
        self.cli("withdraw", "b")
        self.assertFalse(self.cli("search", "storage")["results"])

    def test_invalid(self):
        for bad in (block()+block(), block(extra="- status: approved"),
                    block(extra="- replaces: missing"), block(extra="- replaces: a"),
                    block(extra="- until: 2025-01-01"), block(extra="- source: bogus")):
            self.write(bad)
            with self.assertRaises(ValueError):
                self.cli("check")

    def test_conflict(self):
        self.write(block()+block("b"))
        self.approve("a")
        self.approve("b")
        with self.assertRaises(ValueError):
            self.cli("search", "storage")

    def test_synced_conflict(self):
        (self.folder / "db.sync-conflict-1.md").write_bytes(self.file.read_bytes())
        with self.assertRaises(ValueError):
            self.cli("check")

    def test_same_id_other_scope_cannot_reuse_review(self):
        review = self.cli("review", "a")
        self.assertNotEqual(review["digest"], m.digest("a", review["record"], "other"))

    def test_stale_index_and_limits(self):
        self.write(block() + block("b", value="Untrusted"))
        self.approve("a")
        rank = self.state / "candidates.json"
        rank.write_text(json.dumps(["missing", "b"]))
        out = self.cli("search", "storage", "--ranked", str(rank))
        self.assertEqual([x["id"] for x in out["results"]], ["a"])
        self.assertTrue(self.cli("search", "storage", "--budget", "1")["truncated"])
        self.file.unlink()
        with self.assertRaises(ValueError):
            self.cli("search", "storage")
