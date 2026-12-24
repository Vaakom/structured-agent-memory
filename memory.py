"""SAM/1. Read only one explicitly authorized scope. History never grants trust."""
import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import re

from sam import load_json, locked, write_json

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}")
REQUIRED = {"key", "kind", "author", "source", "recorded", "from", "text"}
KINDS = {"decision", "fact", "preference", "experience", "mistake", "procedure"}


def day(value):
    date = dt.date.fromisoformat(value)
    if value != date.isoformat():
        raise ValueError("Expected YYYY-MM-DD")
    return date


def parse(text):
    blocks = text.split("\n## ")
    if blocks.pop(0).strip() != "# SAM/1" or not blocks:
        raise ValueError("Expected # SAM/1 and at least one record")
    for block in blocks:
        if not block.strip():
            raise ValueError("Missing record ID")
        uid, *lines = block.strip().splitlines()
        if not NAME.fullmatch(uid):
            raise ValueError("Invalid record ID")
        r = {}
        for line in lines:
            if not line.strip():
                continue
            field, sep, value = line.partition(": ")
            if not field.startswith("- ") or not sep or not value.strip() or field[2:] in r:
                raise ValueError("Malformed field or duplicate")
            r[field[2:]] = value.strip()
        if not REQUIRED <= r.keys() or r.keys() - REQUIRED - {"until", "replaces"}:
            raise ValueError("Unknown or missing field")
        if not NAME.fullmatch(r["key"]) or r["kind"] not in KINDS:
            raise ValueError("Invalid key or kind")
        day(r["recorded"])
        start = day(r["from"])
        if "until" in r and day(r["until"]) <= start:
            raise ValueError("Empty validity interval")
        yield uid, r


def load(folder):
    records = {}
    if not folder.is_dir() or folder.resolve() != folder.absolute():
        raise ValueError("Missing or redirected scope")
    for file in sorted(folder.glob("*.md")):
        if ".sync-conflict-" in file.name:
            raise ValueError("Resolve synchronized conflicts before reading")
        if file.resolve() != file.absolute():
            raise ValueError("Redirected record file")
        for uid, record in parse(file.read_text(encoding="utf-8-sig")):
            if uid in records:
                raise ValueError("Duplicate record ID")
            records[uid] = record
    for uid, record in records.items():
        prev = record.get("replaces")
        if prev is not None:
            old = records.get(prev)
            if (not old or old["key"] != record["key"]
                    or old["kind"] != record["kind"] or old["from"] >= record["from"]):
                raise ValueError("Invalid replacement or cycle")
    return records


def digest(uid, r, scope=""):
    return hashlib.sha256(json.dumps([scope, uid, r], sort_keys=True).encode()).hexdigest()


def active(records, approvals, at, scope=""):
    """Fail closed on an edited or missing approved block. Never revive a predecessor."""
    day(at)
    replaced = set()
    eligible = {}
    for uid, expected in approvals.items():
        if isinstance(expected, dict) and expected.get("withdrawn"):
            if expected["from"] <= at and expected.get("replaces"):
                replaced.add(expected["replaces"])
            continue
        if uid not in records or digest(uid, records[uid], scope) != expected["digest"]:
            raise ValueError("Approved record missing or changed. Review required.")
        r = records[uid]
        if r["from"] > at:
            continue
        if "replaces" in r:
            replaced.add(r["replaces"])
        if "until" not in r or at < r["until"]:
            eligible[uid] = r
    current = {}
    for uid, r in eligible.items():
        if uid in replaced:
            continue
        if r["key"] in current:
            raise ValueError("Conflicting active records for one key")
        current[r["key"]] = uid
    return {uid: eligible[uid] for uid in current.values()}


def search(current, query, limit=3, budget=1500, ranked=()):
    """Only take ranking hints. Never return text from an external index."""
    if budget < 1 or limit < 1:
        raise ValueError("Positive limits required")
    words = query.casefold().split()
    if not words:
        raise ValueError("Empty query")
    order = dict.fromkeys(ranked)
    rows = []
    matched = 0
    for uid in dict.fromkeys([*order, *sorted(current)]):
        if uid not in current:
            continue
        r = current[uid]
        haystack = " ".join((uid, r["key"], r["text"])).casefold()
        if not all(w in haystack for w in words):
            continue
        matched += 1
        row = {"id": uid, "text": r["text"], "source": r["source"]}
        size = len(json.dumps(row, ensure_ascii=False)) + 2
        if size <= budget and len(rows) < limit:
            rows.append(row)
            budget -= size
    return {"results": rows, "matched": matched, "truncated": matched > len(rows)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--scope", required=True)
    parser.add_argument("--at", default=dt.datetime.now(dt.UTC).date().isoformat())
    parser.add_argument("--limit", type=int, default=3)
    parser.add_argument("--budget", type=int, default=1500)
    parser.add_argument("--ranked", type=Path, help="Local JSON array of candidate IDs")
    parser.add_argument("action", choices=["check", "review", "approve", "withdraw", "search"])
    parser.add_argument("value", nargs="?")
    parser.add_argument("--digest", help="Exact checksum from review")
    args = parser.parse_args()
    root, state = args.root.resolve(), args.state.resolve()
    if (not NAME.fullmatch(args.scope) or root.is_relative_to(state)
            or state.is_relative_to(root)):
        parser.error("Use a simple scope and separate state and root")
    folder = root / "records" / args.scope
    path = state / "approvals" / (args.scope + ".json")
    with locked(state):
        approvals = load_json(path)
        uid = args.value
        if args.action == "withdraw":
            if uid not in approvals:
                parser.error("Unknown approval")
            approvals[uid]["withdrawn"] = True
            write_json(path, approvals)
            return
        records = load(folder)
        if args.action in ("review", "approve"):
            if uid not in records:
                parser.error("Unknown record")
            checksum = digest(uid, records[uid], args.scope)
            if args.action == "review":
                return {"scope": args.scope, "id": uid, "record": records[uid], "digest": checksum}
            if args.digest != checksum:
                parser.error("Review this exact version first")
            approvals[uid] = {"digest": checksum, "from": records[uid]["from"],
                              "replaces": records[uid].get("replaces")}
            write_json(path, approvals)
            return
        current = active(records, approvals, args.at, args.scope)
        if args.action == "check":
            return {"records": len(records), "approved": len(approvals), "active": len(current)}
        ranked = load_json(args.ranked) if args.ranked else []
        if not isinstance(ranked, list) or not all(isinstance(s, str) for s in ranked):
            parser.error("Expected ranked record IDs")
        return search(current, uid or "", args.limit, args.budget, ranked)


if __name__ == "__main__":
    try:
        result = main()
        if result is not None:
            print(json.dumps(result, ensure_ascii=False))
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise SystemExit(str(error))
