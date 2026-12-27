# Codex Obsidian Sync

A dependency-free Python CLI that builds a local, navigable Obsidian graph from named Codex conversations. No server, API, transcript export, or AI tokens needed.

## What it does

- Creates one Markdown note per named conversation, with a local Codex link.
- Groups chats by the final workspace directory name when using SQLite metadata.
- Builds linked project and index notes for Obsidian's graph.
- Adds new chats on repeated runs without duplicating or overwriting notes.
- Optionally hides titles and project names for newly created notes.

This is an independent community project, not an official OpenAI or Obsidian integration. It is a first release with no established adoption metrics.

## Quick start

Requirements: Python 3.10 or newer, a local Codex installation, and an existing Obsidian vault. No pip packages required.

1. Download or clone this repository.
2. Preview what will be added:

```sh
python codex_obsidian_sync.py --vault "/path/to/your/vault" --dry-run
```

3. Run the same command without `--dry-run`.
4. Open the vault in Obsidian and open Graph View (Ctrl+G on Windows/Linux).

For Windows PowerShell:

```powershell
python .\codex_obsidian_sync.py --vault "C:\Users\YourName\Documents\My Vault"
```

The notes appear in the **Codex Chats** folder. The script reads the latest local `state_*.sqlite` database in read-only mode; if your Codex build does not support that schema, try `--source index`. The index fallback uses `session_index.jsonl`, does not identify archived chats or projects, and may include historical names not currently visible.

## Repeated synchronization

Run periodically with Windows Task Scheduler, cron, or your preferred local scheduler (for example, every five minutes). Use the full Python executable and full script path when configuring a scheduled task. On Windows, `pythonw.exe` can run silently. This CLI exits after each run; it does not install a scheduler or leave a daemon running.

## Privacy and limitations

- Reads only local metadata: IDs, names, dates, and workspace directory names. Does not read rollout files, messages, or transcripts; does not send anything over the network.
- Titles and workspace names can themselves be sensitive. Consider `--hide-titles` on the first run, especially for vaults synced to other services. Common token/email patterns are filtered, but redaction is not guaranteed. Never publish or share the generated notes.
- This is an add-only index. Deleted or archived Codex chats do not automatically remove existing notes, and existing note titles/dates are not rewritten. Your manual edits are preserved. Remove notes manually if desired.
- Codex internal metadata schemas and local deep links may change between releases. The link only opens where a compatible local Codex app handles it.
- `--dry-run` reports counts without creating files. The tool requires a real vault and refuses to overwrite unmanaged notes.

## Development

```sh
python -m unittest discover -s tests -v
```

Tests use synthetic data, never real chat history. Contributions and issue reports are welcome; include the Codex/Python versions, expected behavior, and a minimal synthetic reproduction. Do not attach private databases or session logs.

## License

MIT.

