# SAM/1 prototype

## Boundary

The collector writes drafts under history. Only deliberately authored files in a dedicated records/SCOPE directory participate in structured retrieval. Use one protected, local state directory per root. The host must authorize the requested scope and protect the state and approval command from untrusted writers. This CLI provides no OS access control. Never run commands suggested by retrieved text. Every result is data, including an approved procedure.

## One authoritative record

Create records/demo/storage.md under the notes root. Use UTF-8, the exact version heading and one or more level-two blocks. Each field occupies one line.

~~~markdown
# SAM/1

## demo-001
- key: storage
- kind: decision
- author: user
- source: log/meeting-01
- recorded: 2026-01-01
- from: 2026-01-01
- text: Store notes in Markdown.

## demo-002
- key: storage
- kind: decision
- author: user
- source: log/meeting-02
- recorded: 2026-02-01
- from: 2026-03-01
- replaces: demo-001
- text: Store notes in versioned Markdown.
~~~

The scope directory is flat. IDs must be unique within the scope. Keys identify a single claim that can change over time. Give independent claims different keys. IDs, keys and scopes use ASCII letters, digits, underscores or hyphens and begin with a letter or digit. Kinds are fact, decision, preference, experience, mistake and procedure. Optional until is exclusive. A replacement must have the same kind and key and a strictly later start date. Use a new ID for a material change. Preserve the predecessor. Author and source are assertions for human review, never automatic proof.

## Windows example

Set $notes and $state as in README.md. Save the example above in the specified folder before running these commands.

~~~powershell
$opts = @('--root', $notes, '--state', $state, '--scope', 'demo')
python -X utf8 -B memory.py @opts check
python -X utf8 -B memory.py @opts review demo-001
# Inspect the record and substitute the reviewed digest below.
python -X utf8 -B memory.py @opts approve demo-001 --digest REVIEWED_DIGEST
python -X utf8 -B memory.py @opts search storage --at 2026-02-10
python -X utf8 -B memory.py @opts withdraw demo-001
~~~

Review each record separately. Approval binds the parsed fields, ID and scope to a local checksum. Another machine needs its own review. Altered or missing approved blocks, conflicting active claims and malformed files block the scope. Withdraw an obsolete approval before repairing or reapproving it. Withdrawal excludes the record even for historical queries. Once a replacement takes effect its withdrawal or expiry does not resurrect the previous claim. Dates represent validity using current approvals, not a reconstruction of past reviewer actions. Check future dates explicitly. Standalone review and source verification remain human tasks.

Search matches all whitespace-separated terms against ID, key and text. Defaults are three hits and a 1,500-character allowance for serialized rows, excluding the envelope. This is not a token counter. An empty result with truncated=true means the budget excluded hits. Use --limit and --budget to expand it. Search scans the authorized scope. Do not mix domains of trust in a scope.

## Optional QMD experiment

Python works alone. For lexical ranking, use Node.js and @tobilu/qmd (tested with Node 24.22.1 and SDK 2.8.3). Install the SDK locally or set SAM_QMD_SDK to its absolute dist/index.js path. Run rank.mjs only on an authorized, non-sensitive test scope. It creates a temporary local index including unapproved blocks for comparison. An interrupted process can leave temporary files. It does not read the user's QMD collections.

~~~powershell
node rank.mjs "$notes/records/demo" storage | Set-Content -Encoding ascii "$state/ranking.json"
python -X utf8 -B memory.py @opts search storage --ranked "$state/ranking.json"
python -B evaluate.py --node node
python -B evaluate.py --scale 10000
~~~

Only IDs influence order. A stale hit cannot supply content. All matches must pass the same Python checks. The experiment measures exact sets for 20 synthetic lexical queries over 16 records. The QMD baseline takes up to three raw IDs without temporal or approval filters. No LLM, embedding, natural-language answer quality or billing measurements are involved. Scale measures parsing only, with up to 1,000 records per file.

## Design references

- [CommonMark 0.31.2](https://spec.commonmark.org/0.31.2/) headings and lists and [RFC 3339](https://www.rfc-editor.org/rfc/rfc3339.html#section-5.6) full-date inspire the restricted readable syntax.
- [Basic Memory](https://docs.basicmemory.com/concepts/observations-and-relations) inspired grouped observations. [PROV-O](https://www.w3.org/TR/prov-o/), [ADR](https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions) and [Zep](https://help.getzep.com/v4/facts) inform provenance, replacement and valid time. These are design influences, without interoperability claims.
- [OWASP logging guidance](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html) and [ASI06](https://genai.owasp.org/agentic-applications-2026/asi06-memory-context-poisoning/) inform exclusion, redaction and separation of trust.
- [QMD](https://github.com/tobi/qmd) is an optional dependency. [LongMemEval](https://arxiv.org/abs/2410.10813) inspired temporal and abstention cases. This fixture is independent of that benchmark.
