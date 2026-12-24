# Structured Agent Memory (SAM)

SAM turns selected Codex conversations into local Markdown notes. A note keeps the original question, an excerpt of the latest answer, timestamped dialogue and suggested links to existing decision, troubleshooting and preference journals. Review suggestions before treating them as facts.

The current collector supports Codex Desktop and the Obsidian Codex Panel on Windows. The output works with any Markdown editor. Classification uses local rules, with Russian headings and Russian and English keywords. No model, network service or editor plugin is required.

## Run a scan

Use Python 3.12 on Windows. In PowerShell, set the workspace to the exact working directory recorded by Codex. Use a dedicated state directory outside the output tree and outside cloud sync.

```powershell
$notes = Join-Path $env:USERPROFILE 'Documents\AgentNotes'
$state = Join-Path $env:LOCALAPPDATA 'StructuredAgentMemory'
$workspace = Join-Path $env:USERPROFILE 'Projects\Example'
python -B sam.py --root $notes --state $state --workspace $workspace
```

Repeat `--workspace` for additional directories. With no workspace argument, only sessions rooted at the output directory qualify. SAM reads `sessions` and `archived_sessions` inside `--codex-home`, `CODEX_HOME` or the default `~/.codex`. Give each configuration its own state directory.

## What gets saved

- The first scan starts with the preceding 30 days. Later scans check size and modification time and process changed logs. The original JSONL files remain under Codex control.
- The state directory contains a rolling 30-day buffer of filtered messages, local hashes, a scan cache and up to three prior note versions per thread for up to 30 days. Expiration runs during scans.
- Selected topics persist under `history/topics/YYYY/MM`. Dates use UTC+3 and message times use UTC. Rules in [topics.py](topics.py) select topics and short confirmations in context. Results may group unrelated turns or miss relevant ones.
- Optional journal targets are `context/Logs/Decision Log.md`, `context/Logs/Bugs and Gotchas.md` and `context/Memory/Preferences.md` under the output root. SAM suggests links when these files exist. It leaves edits to the journals to the reader.

## Scheduling and sync

After checking the first scan, run `.\install.ps1 -Root $notes -State $state -Workspace $workspace` with a working pythonw.exe on PATH, or pass its path via `-Python`. This registers a per-user Windows task called **Structured Agent Memory** every five minutes. Check `status.json` in the state directory for errors. Disable the task in Windows Task Scheduler to stop automatic scans.

For two computers, share the notes and run a separate task with local state on each machine. SAM checks the last locally written hash before replacing an existing note. Resolve conflicting edits manually. Concurrent edits before synchronization can still conflict.

## Privacy and tests

SAM filters known framework messages and masks common credential formats. Free text, filenames and links can still contain sensitive information. Keep generated content outside the source checkout. Test with synthetic fixtures using `python -B -m unittest -v test_archive`.

## Exclusion and local removal

Start a user message with “Не сохраняй этот чат”, “Не сохраняй эту переписку” or “Do not save this chat” to stop new imports for that thread on this machine. A scan checks the whole changed log before publishing. The marker survives moving the log to archived sessions. The recent buffer for this ID is removed. Existing notes and backups stay until explicitly removed. Unchanged old sessions are not rescanned on upgrade.

Removing a generated note suppresses regeneration at its tracked path. For explicit removal, review the thread UUID and run `python -B sam.py --root $notes --state $state --forget-thread UUID` using the same root and local state as the collector. This excludes the UUID, removes local recent data, verified generated notes and backup versions, and requests an index refresh. Modified notes are protected and reported by count. Repeat on other machines. Refresh external indexes separately. The command cannot erase Codex originals, untracked copies, independently authored records or remote backups. Keep the local state secure. Losing it also loses exclusions and ownership checks.

## Experimental structured memory

See [SAM/1](SAM-1.md) for the manual review and retrieval CLI. Collection never grants approval. Run all tests from this directory on Windows with Python 3.12 using `python -B -m unittest discover -v`. Run the synthetic retrieval checks with `python -B evaluate.py`. No package install is required.
