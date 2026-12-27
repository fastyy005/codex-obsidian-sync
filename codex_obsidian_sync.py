"""Read named local Codex sessions into an Obsidian Markdown graph.

No network, dependencies, API keys, transcript reads or background process.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
from pathlib import Path, PureWindowsPath
import re
import sqlite3
import sys
from dataclasses import dataclass
from collections import Counter
from contextlib import closing

UUID = re.compile(r"^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$", re.I)
MARKER = "<!-- codex-obsidian-sync:v1 -->"
THREAD = re.compile(r"<!-- thread: ([0-9a-f-]{36}) -->", re.I)
SENSITIVE = re.compile(r"(?i)(?:sk-[\w-]{12,}|gh[pousr]_[\w-]{12,}|github_pat_[\w-]{12,}|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,})")
SOURCES = ("user", "voice_chat", "agent_created_thread")


@dataclass(frozen=True)
class Chat:
    id: str
    title: str
    updated: str = ""
    project: str = "Uncategorized"


def text(value: object, limit: int = 110) -> str:
    """Make labels safe for filenames and internal Markdown links."""
    value = SENSITIVE.sub("[redacted]", str(value or ""))
    value = re.sub(r"[\x00-\x1f\\/:*?\"<>|\[\]#^]", " ", value)
    value = re.sub(r"\s+", " ", value).strip(" .")[:limit].rstrip(" .")
    return value or "Untitled"


def time_label(val: object) -> str:
    if isinstance(val, (int, float)):
        return dt.datetime.fromtimestamp(val, tz=dt.timezone.utc).isoformat(timespec="seconds")
    return str(val or "")[:40]


def project_name(cwd: str) -> str:
    # Store only the final directory name, not the full workspace path.
    if not cwd:
        return "Uncategorized"
    value = cwd.removeprefix("\\\\?\\")
    p = PureWindowsPath(value) if "\\" in value else Path(value)
    return text(p.name or "Uncategorized", 70)


def load_index(home: Path) -> list[Chat]:
    """Use names in the session index, never rollout/transcript files."""
    records: dict[str, Chat] = {}
    with (home / "session_index.jsonl").open(encoding="utf-8") as f:
        for line in f:
            try:
                row = json.loads(line)
                ident = str(row.get("id", "")).lower()
                name = row.get("thread_name")
                if UUID.fullmatch(ident) and isinstance(name, str) and name.strip():
                    records[ident] = Chat(ident, text(name), time_label(row.get("updated_at")))
            except (ValueError, AttributeError):
                # An in-progress final JSON line can be incomplete.
                continue
    return list(records.values())


def load_db(home: Path) -> list[Chat]:
    """Read only named, non-archived conversations from local SQLite state."""
    candidates = sorted(
        (p for p in home.glob("state_*.sqlite") if p.stem.split("_")[-1].isdigit()),
        key=lambda p: int(p.stem.split("_")[-1]), reverse=True,
    )
    if not candidates:
        raise FileNotFoundError("No Codex state database found; try --source index.")
    uri = candidates[0].resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=3)) as conn:
        conn.execute("PRAGMA query_only=ON")
        rows = conn.execute(
            "SELECT id,name,updated_at,cwd FROM threads "
            "WHERE archived=0 AND name IS NOT NULL AND trim(name)<>'' "
            "AND thread_source IN (?,?,?) ORDER BY created_at", SOURCES,
        )
        return [
            Chat(ident.lower(), text(name), time_label(updated), project_name(cwd))
            for ident, name, updated, cwd in rows
            if isinstance(ident, str) and UUID.fullmatch(ident)
        ]


def write_new(path: Path, body: str) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as f:
        f.write(body.rstrip() + "\n")


def ensure_note(path: Path, content: str) -> None:
    if path.is_symlink():
        raise ValueError(f"Refusing symlink: {path.name}")
    if not path.exists():
        write_new(path, content)
    elif not path.read_text(encoding="utf-8").startswith(MARKER):
        raise ValueError(f"Refusing to edit an unmanaged note: {path.name}")


def append_link(path: Path, link: str) -> None:
    if path.is_symlink():
        raise ValueError(f"Refusing symlink: {path.name}")
    content = path.read_text(encoding="utf-8")
    if not content.startswith(MARKER):
        raise ValueError(f"Refusing to edit an unmanaged note: {path.name}")
    if link not in content:
        with path.open("a", encoding="utf-8", newline="\n") as f:
            f.write("\n- " + link + "\n")


def sync(vault: Path, chats: list[Chat], *, dry_run: bool = False,
         hide_titles: bool = False) -> dict[str, int]:
    vault = vault.expanduser().resolve()
    if not (vault / ".obsidian").is_dir():
        raise ValueError("Not an Obsidian vault: choose its root directory.")
    folder = vault / "Codex Chats"
    if folder.is_symlink() or folder.resolve().parent != vault:
        raise ValueError("Unsafe output directory")
    existing = {}
    if folder.exists():
        for path in folder.glob("*.md"):
            if path.is_symlink():
                continue
            content = path.read_text(encoding="utf-8")
            if content.startswith(MARKER):
                m = THREAD.search(content)
                if m and UUID.fullmatch(m.group(1)):
                    existing[m.group(1).lower()] = path
    result = Counter(available=len(chats), existing=len(existing), added=0)
    if dry_run:
        result["would_add"] = len({c.id for c in chats if c.id not in existing})
        return dict(result)
    folder.mkdir(exist_ok=True)
    index = folder / "Codex Chat Index.md"
    ensure_note(index, f"{MARKER}\n# Codex Chat Index\n\nLocal chat metadata; transcripts remain in Codex.\n\n## Projects")
    for chat in chats:
        if not UUID.fullmatch(chat.id):
            continue
        ident = chat.id.lower()
        title = f"Chat {ident[:8]}" if hide_titles else text(chat.title)
        group = "Private" if hide_titles else text(chat.project, 70)
        group_stem = f"Project - {group}"
        group_path = folder / (group_stem + ".md")
        ensure_note(group_path, f"{MARKER}\n# {group}\n\n[[Codex Chats/Codex Chat Index|Index]]\n\n## Chats")
        append_link(index, f"[[Codex Chats/{group_stem}|{group}]]")
        current = existing.get(ident)
        if current is None:
            current = folder / f"{title} ({ident}).md"
            if current.is_symlink() or current.exists():
                raise ValueError(f"Refusing to overwrite note: {current.name}")
            display = f"{MARKER}\n<!-- thread: {ident} -->\n# {title}\n\n"
            display += f"Project: [[Codex Chats/{group_stem}|{group}]]\n\n"
            if chat.updated:
                display += f"Indexed update: {chat.updated}\n\n"
            display += f"[Open local thread](codex://threads/{ident}?hostId=local)\n\n"
            display += "Metadata only. Full conversation remains in Codex."
            write_new(current, display)
            existing[ident] = current
            result["added"] += 1
        # Recover from interrupted runs; avoid duplicating existing links.
        append_link(group_path, f"[[Codex Chats/{current.stem}]]")
    return dict(result)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vault", type=Path, required=True, help="Obsidian vault root")
    parser.add_argument("--codex-home", type=Path,
                        default=Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")))
    parser.add_argument("--source", choices=("sqlite", "index"), default="sqlite",
                        help="sqlite includes workspace grouping and excludes archived chats")
    parser.add_argument("--dry-run", action="store_true", help="Report counts without writing notes")
    parser.add_argument("--hide-titles", action="store_true", help="Use generic titles for newly created notes")
    args = parser.parse_args(argv)
    try:
        chats = load_db(args.codex_home.expanduser()) if args.source == "sqlite" else load_index(args.codex_home.expanduser())
        print(json.dumps(sync(args.vault, chats, dry_run=args.dry_run, hide_titles=args.hide_titles)))
        return 0
    except (OSError, sqlite3.Error, ValueError) as ex:
        print(f"Sync failed: {ex}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())


