"""Synthetic retrieval checks. No chat data or user index required."""
import argparse
import json
from pathlib import Path
import statistics
import subprocess
import tempfile
import time

import memory as m


def example(i, key, value, start="2026-01-01", extra=""):
    return f"""
## rec{i}
- key: {key}
- kind: fact
- author: synthetic
- source: fixture/{i}
- recorded: 2026-01-01
- from: {start}
- text: {value}
{extra}"""


def benchmark(folder, node):
    blocks, cases, approvals = [], [], {}
    def add(key, text, trusted=True, start="2026-01-01", extra=""):
        i = len(blocks)
        blocks.append(example(i, key, text, start, extra))
        uid, r = next(m.parse("# SAM/1\n" + blocks[-1]))
        if trusted:
            approvals[uid] = {"digest": m.digest(uid, r)}
        return uid

    for topic in ["orchid", "cobalt", "maple", "signal"]:
        a = add(topic, topic + " original")
        b = add(topic, topic + " revised", True, "2026-06-01", "- replaces: " + a)
        c = add(topic + "-extra", topic + " supplementary")
        add(topic + "-draft", topic + " unconfirmed", False)
        cases.extend([(topic + " supplementary", "2026-07-01", {c}),
                      (topic, "2026-07-01", {b, c}),
                      (topic, "2026-02-01", {a, c}),
                      (topic + " original", "2026-07-01", set()),
                      (topic + " unconfirmed", "2026-07-01", set())])
    (folder / "cases.md").write_text("# SAM/1\n" + "".join(blocks), encoding="utf-8")
    records = m.load(folder)
    if node:
        before = time.perf_counter()
        raw = subprocess.check_output([node, str(Path(__file__).with_name("rank.mjs")),
                                       str(folder), *[case[0] for case in cases]])
        ranks = json.loads(raw)
        print("QMD full batch ms", round((time.perf_counter()-before)*1000, 1))
        print("QMD median lex ms", round(statistics.median(r["ms"] for r in ranks), 3))
    scores = {"sam": 0}
    times = []
    for i, (q, date, expected) in enumerate(cases):
        start = time.perf_counter()
        current = m.active(records, approvals, date)
        actual = m.search(current, q)
        times.append((time.perf_counter()-start)*1000)
        scores["sam"] += {r["id"] for r in actual["results"]} == expected
        if node:
            ids = ranks[i]["ranked"]
            scores["qmd_top3"] = scores.get("qmd_top3", 0) + (set(ids[:3]) == expected)
            result = m.search(current, q, ranked=ids)
            scores["sam_ranked"] = scores.get("sam_ranked", 0) + (
                {r["id"] for r in result["results"]} == expected)
    print("Exact set match /20", scores, "SAM median ms (loaded)", round(statistics.median(times), 3))
    if scores["sam"] != 20 or scores.get("sam_ranked", 20) != 20:
        raise SystemExit(1)


def scale(folder, n):
    if not 1 <= n <= 1_000_000:
        raise ValueError("Invalid size")
    for start in range(0, n, 1000):
        with (folder / f"{start}.md").open("w", encoding="utf-8") as f:
            f.write("# SAM/1\n")
            for i in range(start, min(start+1000, n)):
                f.write(example(i, f"key{i}", "synthetic example"))
    before = time.perf_counter()
    records = m.load(folder)
    print("Load", len(records), "records (ms)", round((time.perf_counter()-before)*1000, 1))


if __name__ == "__main__":
    arg = argparse.ArgumentParser()
    arg.add_argument("--node", help="Node executable for optional QMD measurement")
    arg.add_argument("--scale", type=int)
    args = arg.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        directory = Path(temp).resolve()
        if args.scale:
            scale(directory, args.scale)
        else:
            benchmark(directory, args.node)
