"""SAM: local, selective Markdown history from Codex session logs."""

import argparse
from contextlib import contextmanager
import datetime as d
import hashlib
import json
import os
import pathlib as p
import re
import sys
import uuid

import topics

MASK = "[секрет скрыт]"
OPT_OUT = re.compile(
    r"^\s*(?:пожалуйста,?\s+)?(?:не\s+сохраняй\s+(?:этот\s+чат|эту\s+переписку|этот\s+диалог)"
    r"|(?:do not|don't)\s+save\s+this\s+(?:chat|conversation))(?=$|[\s.!?,;])",
    re.I,
)
TABLE = str.maketrans(
    "qwertyuiop[]asdfghjkl;'zxcvbnm,./QWERTYUIOP{}ASDFGHJKL:\"ZXCVBNM<>?",
    "йцукенгшщзхъфывапролджэячсмитьбю.ЙЦУКЕНГШЩЗХЪФЫВАПРОЛДЖЭЯЧСМИТЬБЮ,",
)
WORDS = {
    "да",
    "нет",
    "привет",
    "спасибо",
    "хорошо",
    "делай",
    "когда",
    "история",
    "архиватор",
    "будет",
    "писать",
    "работать",
    "что",
    "где",
    "как",
    "сохранить",
    "сохрани",
    "исправь",
    "проверь",
    "запуск",
    "ошибка",
    "решение",
    "проект",
    "нужно",
    "диск",
    "на",
}
EN = {
    "obsidian",
    "codex",
    "windows",
    "python",
    "powershell",
    "github",
    "markdown",
    "json",
    "api",
    "history",
    "private",
    "context",
    "tools",
    "products",
    "skills",
    "readme",
    "plugin",
    "test",
    "run",
    "status",
    "git",
    "npm",
    "pip",
    "token",
    "password",
    "key",
    "secret",
}
INJECT = re.compile(
    r"^\s*(?:# AGENTS\.md instructions|<environment_context>|<permissions instructions>|<collaboration_mode>|<turn_aborted>|<system_reminder>|<user_instructions>|<INSTRUCTIONS>|<skills_instructions>)"
)


def redact(t):
    # Mask userinfo before building snippets, titles, filenames or the spool.
    t = re.sub(
        r"(?i)\b([a-z][a-z0-9+.-]*://)[^/\s?#@]+@",
        lambda m: m[1] + MASK + "@", t,
    )
    t = re.sub(
        r'(?i)("(?:password|secret|access_token|api_key|token)"\s*:\s*")[^"]*"',
        lambda m: m[1] + MASK + '"',
        t,
    )
    t = re.sub(
        r"(?im)(authorization\s*:\s*)(?:bearer|basic)\s+\S+", lambda m: m[1] + MASK, t
    )
    t = re.sub(
        r"-----BEGIN [^-]*PRIVATE KEY-----.*?(?:-----END [^-]*PRIVATE KEY-----|\Z)",
        MASK,
        t,
        flags=re.DOTALL,
    )
    t = re.sub(
        r"(?i)\b(?:sk-[A-Za-z0-9_-]{12,}|gh[pousr]_[A-Za-z0-9_]{12,}|github_pat_[A-Za-z0-9_]{12,}|AKIA[A-Z0-9]{16}|eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)",
        MASK,
        t,
    )
    t = re.sub(
        r"(?i)(\b(?:bearer|basic)\s+)[A-Za-z0-9+/=_\-.]+", lambda m: m[1] + MASK, t
    )
    t = re.sub(
        r"(?im)((?:пароль(?:\s+приложения)?|password|passwd|pwd|токен|token|api[_ -]?key|секрет|secret|authorization|ключ\s+(?:api|доступа))\s*(?:[:=]|\bэто\b)\s*)(?:[\"'][^\"'\r\n]*[\"']|[^\s,;]+)",
        lambda m: m[1] + MASK,
        t,
    )
    t = re.sub(r"(?i)(https?://[^/\s:@]+:)[^@\s/]+@", lambda m: m[1] + MASK + "@", t)
    return re.sub(
        r"(?i)([?&](?:token|key|password|secret|access_token)=)[^&\s)]+",
        lambda m: m[1] + MASK,
        t,
    )


def layout(t, words=WORDS):
    if chr(96) * 3 in t or re.search(r"https?://|[A-Za-z]:[\\/]|[/\\]\w|[А-Яа-яЁё]", t):
        return t
    tokens = re.findall(r"[A-Za-z{}\[\];\',.<>/?]+", t)
    if not tokens:
        return t
    known = sum(
        x.lower() not in EN and x.translate(TABLE).lower().strip(".,!?;:") in words
        for x in tokens
    )
    if known < (1 if len(tokens) == 1 else 2) or known / len(tokens) < 0.45:
        return t
    return re.sub(
        r"[A-Za-z{}\[\];\',.<>/?]+",
        lambda m: (
            m[0]
            if m[0].lower() in EN
            else (m[0][:-1].translate(TABLE) + ",")
            if m[0].endswith(",")
            else m[0].translate(TABLE)
        ),
        t,
    )


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp-" + uuid.uuid4().hex)
    try:
        with tmp.open("wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def read(path, root, workspaces=None):
    rows = []
    with path.open("rb") as f:
        try:
            meta = json.loads(f.readline()).get("payload", {})
        except ValueError:
            return None
        if not isinstance(meta.get("source", "vscode"), str):
            return None
        if meta.get("thread_source") not in (None, "user", "agent_created_thread"):
            return None
        origin = meta.get("originator")
        allowed = (
            workspaces
            if isinstance(workspaces, dict)
            else {
                name: workspaces or (root,)
                for name in ("obsidian_codex_panel", "Codex Desktop")
            }
        )
        if p.Path(meta.get("cwd", "")) not in allowed.get(origin, ()):
            return None
        try:
            uuid.UUID(meta.get("id", ""))
        except ValueError:
            return None
        for raw in f:
            if not raw.endswith(b"\n"):
                break
            e = json.loads(raw)
            q = e.get("payload", {})
            if e.get("type") != "response_item" or q.get("type") != "message":
                continue
            role = q.get("role")
            if role not in ("user", "assistant"):
                continue
            if role == "assistant" and (
                q.get("channel") not in (None, "final")
                or q.get("phase") not in (None, "final_answer")
            ):
                continue
            t = "\n".join(
                c.get("text", "")
                for c in q.get("content", [])
                if c.get("type") in ("input_text", "output_text", "text")
            )
            if role == "user" and t.lstrip().startswith(
                (
                    "The following is the Codex agent history",
                    ">>> RETAINED USER INSTRUCTIONS",
                )
            ):
                return None
            if (
                t.strip()
                and not INJECT.match(t)
                and not t.startswith(
                    (
                        "<app-context>",
                        "<subagent_notification>",
                        "<environment_context",
                        "<turn_aborted",
                    )
                )
            ):
                rows.append((e.get("timestamp", ""), role, t, q.get("id")))
    return meta, rows


def clean(rows):
    seen = set()
    words = WORDS
    for stamp, role, text, mid in rows:
        key = mid or (stamp, role, text)
        if key in seen:
            continue
        seen.add(key)
        if role == "user":
            text = layout(text.strip(), words)
        text = redact(text.strip())
        yield [stamp, role, text]


def write_json(path, value):
    atomic(path, json.dumps(value, ensure_ascii=False, indent=2).encode())


def load_json(path):
    return json.loads(path.read_bytes()) if path.exists() else {}


def journal(runtime, thread):
    return runtime / "pending" / (thread + ".json")


def safe_note(root, name):
    folder = root / "history" / "topics"
    dest = root / name
    if (p.Path(name).is_absolute() or ".." in p.Path(name).parts
            or dest.suffix != ".md" or not dest.is_relative_to(folder)
            or dest.resolve() != dest.absolute()
            or not dest.resolve().is_relative_to(root.resolve())):
        raise ValueError("Invalid generated path")
    return dest


def recover(thread, root, runtime, state, hashes):
    pending = journal(runtime, thread)
    if not pending.exists():
        return
    op = load_json(pending)
    dest = safe_note(root, op["name"])
    if dest.exists():
        actual = hashlib.sha256(dest.read_bytes()).hexdigest()
        if actual == op["digest"]:
            hashes[op["name"]] = actual
            write_json(state, hashes)
        elif actual != hashes.get(op["name"]):
            raise ValueError("Edited note protected: " + thread)
    pending.unlink()


def exclude(runtime, thread):
    marker = runtime / "excluded" / thread
    if not marker.exists():
        atomic(marker, b"excluded")
    (runtime / "recent" / (thread + ".json")).unlink(missing_ok=True)


def forget(thread, root, runtime):
    """Run under the scan lock. Delete only verified, locally generated files."""
    thread = str(uuid.UUID(thread))
    exclude(runtime, thread)
    atomic(runtime / "refresh-qmd", b"history")
    state = runtime / "published" / (thread + ".json")
    hashes = load_json(state)
    pending = journal(runtime, thread)
    op = load_json(pending)
    remaining = {}
    for name in set(hashes) | ({op["name"]} if op else set()):
        dest = safe_note(root, name)
        if not dest.exists():
            continue
        data = dest.read_bytes()
        allowed = {hashes.get(name)}
        if name == op.get("name"):
            allowed.add(op["digest"])
        if (hashlib.sha256(data).hexdigest() in allowed
                and f"thread_id: {thread}".encode() in data.splitlines()[:6]):
            dest.unlink()
        else:
            remaining[name] = hashes.get(name)
    versions = runtime / "versions" / thread
    for backup in versions.glob("*.md"):
        if (backup.resolve() == backup.absolute()
                and hashlib.sha256(backup.read_bytes()).hexdigest() == backup.stem):
            backup.unlink()
        else:
            raise ValueError("Unverified backup protected")
    if remaining:
        write_json(state, remaining)
    else:
        state.unlink(missing_ok=True)
    pending.unlink(missing_ok=True)
    return len(remaining)


def publish(thread, rows, root, runtime):
    state = runtime / "published" / (thread + ".json")
    hashes = load_json(state)
    recover(thread, root, runtime, state, hashes)
    changed = 0
    blocked = []
    for dest, data in topics.notes(thread, rows, root):
        name = dest.relative_to(root).as_posix()
        safe_note(root, name)
        digest = hashlib.sha256(data).hexdigest()
        if name in hashes and not dest.exists():
            # A previously published note was removed outside SAM.
            continue
        if dest.exists():
            actual = hashlib.sha256(dest.read_bytes()).hexdigest()
            if actual == digest:
                continue
            if actual != hashes.get(name):
                blocked.append(name)
                continue
        if dest.exists():
            backup = runtime / "versions" / thread / (actual + ".md")
            previous = dest.read_bytes()
            if hashlib.sha256(previous).hexdigest() != actual:
                blocked.append(name)
                continue
            atomic(backup, previous)
            for old in sorted(
                backup.parent.glob("*.md"),
                key=lambda f: f.stat().st_mtime,
                reverse=True,
            )[3:]:
                old.unlink()
        atomic(runtime / "refresh-qmd", b"history")
        if (dest.exists() != (name in hashes)
                or (dest.exists() and hashlib.sha256(
                    dest.read_bytes()
                ).hexdigest() != hashes.get(name))):
            blocked.append(name)
            continue
        pending = journal(runtime, thread)
        write_json(pending, {"name": name, "digest": digest})
        atomic(dest, data)
        hashes[name] = digest
        write_json(state, hashes)
        pending.unlink()
        changed += 1
    if blocked:
        raise ValueError("Edited note protected: " + thread)
    return changed


def recent(rows, cutoff):
    return [row for row in rows if d.datetime.fromisoformat(row[0]) >= cutoff]


class Archiver:
    def __init__(self, root, runtime, home=None, workspaces=None):
        self.workspaces = workspaces
        self.root, self.runtime = root, runtime
        self.home = home or p.Path(
            os.environ.get("CODEX_HOME", str(p.Path.home() / ".codex"))
        )
        self.cache = load_json(runtime / "scan.json")

    def scan(self):
        now = d.datetime.now(d.UTC)
        cutoff = now - d.timedelta(days=30)
        start_file = self.runtime / "start.json"
        if not start_file.exists():
            write_json(start_file, {"since": cutoff.isoformat()})
        since = d.datetime.fromisoformat(load_json(start_file)["since"])
        errors = []
        changed = matched = 0
        spool = self.runtime / "recent"
        for backup in (self.runtime / "versions").glob("*/*.md"):
            if backup.stat().st_mtime < cutoff.timestamp() and re.fullmatch(
                "[0-9a-f]{64}", backup.stem
            ):
                backup.unlink()
        for path in spool.glob("*.json"):
            try:
                uuid.UUID(path.stem)
                rows = load_json(path)
                kept = recent(rows, cutoff)
                if not kept:
                    path.unlink()
                elif len(kept) != len(rows):
                    write_json(path, kept)
            except (
                ValueError,
                TypeError,
                AttributeError,
                KeyError,
                IndexError,
                OSError,
            ) as ex:
                errors.append({"file": path.name, "error": type(ex).__name__})
        for name in ("sessions", "archived_sessions"):
            for path in (self.home / name).rglob("*.jsonl"):
                try:
                    stat = path.stat()
                    fp = [stat.st_size, stat.st_mtime_ns]
                    if self.cache.get(str(path)) == fp:
                        continue
                    data = read(path, self.root, self.workspaces)
                    if data:
                        meta, raw = data
                        thread = str(uuid.UUID(meta["id"]))
                        if ((self.runtime / "excluded" / thread).exists()
                                or any(role == "user" and OPT_OUT.match(text)
                                       for _, role, text, _ in raw)):
                            exclude(self.runtime, thread)
                            self.cache[str(path)] = fp
                            continue
                        rows = list(clean(raw))
                        kept = recent(rows, cutoff)
                        if kept:
                            matched += 1
                            write_json(spool / (thread + ".json"), kept)
                            changed += publish(
                                thread, recent(rows, since), self.root, self.runtime
                            )
                    self.cache[str(path)] = fp
                except (
                    ValueError,
                    TypeError,
                    AttributeError,
                    KeyError,
                    IndexError,
                    OSError,
                ) as ex:
                    errors.append(
                        {
                            "file": path.name,
                            "error": str(ex)
                            if str(ex).startswith("Edited note protected:")
                            else type(ex).__name__,
                        }
                    )
        if self.cache != load_json(self.runtime / "scan.json"):
            write_json(self.runtime / "scan.json", self.cache)
        write_json(
            self.runtime / "status.json",
            {
                "checked_utc": now.isoformat(),
                "pid": os.getpid(),
                "changed": changed,
                "matched": matched,
                "errors": errors,
            },
        )
        return errors


@contextmanager
def locked(runtime):
    import msvcrt

    runtime.mkdir(parents=True, exist_ok=True)
    with (runtime / "archive.lock").open("a+b") as lock:
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            sys.exit("Archive busy")
        yield


def run(root, runtime, home=None, workspaces=None, refresh=None):
    """Serialize scans on this machine. A failed index refresh is retried."""
    with locked(runtime):
        errors = Archiver(root, runtime, home, workspaces).scan()
        if refresh:
            folder = root / "history/topics"
            files = {
                str(file.relative_to(folder)): file.stat().st_mtime_ns
                for file in folder.glob("*/*/*.md")
                if ".sync-conflict-" not in file.name
            }
            marker = runtime / "refresh-qmd"
            if files != load_json(runtime / "indexed.json") or marker.exists():
                refresh(folder)
                write_json(runtime / "indexed.json", files)
                marker.unlink(missing_ok=True)
        return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root", type=p.Path, required=True, help="Markdown output root"
    )
    parser.add_argument(
        "--state",
        type=p.Path,
        required=True,
        help="Dedicated local state outside the output tree",
    )
    parser.add_argument(
        "--workspace",
        type=p.Path,
        action="append",
        help="Exact Codex working directory (repeatable, defaults to root)",
    )
    parser.add_argument("--codex-home", type=p.Path)
    parser.add_argument("--forget-thread", type=uuid.UUID,
                        help="Remove owned local copies and exclude this thread ID")
    args = parser.parse_args()
    root = args.root.resolve()
    state = args.state.resolve()
    if state.is_relative_to(root) or root.is_relative_to(state):
        parser.error("Use separate output and state directories")
    if args.forget_thread:
        with locked(state):
            protected = forget(str(args.forget_thread), root, state)
        print(json.dumps({"protected_notes": protected, "refresh_index": True}))
        return int(bool(protected))
    workspaces = [w.resolve() for w in args.workspace] if args.workspace else [root]
    errors = run(root, state, args.codex_home, workspaces)
    print((state / "status.json").read_text(encoding="utf-8"))
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
