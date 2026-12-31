"""The person's own notes, read where they are and kept current in the graph.

Two places are read: the workspace's notes/ folder, where a dropped Notion
export and the pages copied by the Notion connection land, and one folder the person connects, such as an Obsidian vault.
A connected folder is never copied, moved or changed.

Rows made from notes have origin 'notes', so they can be rebuilt alone when a
note changes, and kept when the folder can't be reached for a while.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import unicodedata
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote
from zoneinfo import ZoneInfo

from . import notion
from .connect import ConnectionProblem, save_settings, setting, settings
from .ingest import TEXT_TYPES, link_mentions, load_profile, read_document, split_text
from .store import Store

MAX_NOTES = 20_000
MAX_SIZE = 5_000_000
PAGE_ID = re.compile(r"[ _-]([0-9a-f]{32})$")  # Notion ends each file name with the page's id
FRONT = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.S)
UNSEEN = re.compile(r"<!--.*?-->|%%.*?%%", re.S)  # comments a reader doesn't see, which a web clipping can carry
LINK = re.compile(r"\[\[([^\]|#^\n]+)[^\]\n]*\]\]|\]\((?!\w+://)([^)\s]+\.md)(?:#[^)\s]*)?\)", re.I)
NOTION = re.compile(r"\bnotion\.(?:so|com|site)/[^\s\"')>]*?([0-9a-f]{32})(?![0-9a-f])")
DAY = re.compile(r"(?<!\d)(\d{4}-\d\d-\d\d)(?!\d)")


# -- choosing a folder -------------------------------------------------------


def vaults() -> list[str]:
    """The Obsidian vaults on this computer, from Obsidian's own list."""
    home = Path.home()
    base = {"darwin": home / "Library" / "Application Support",
            "win32": Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")}.get(sys.platform, home / ".config")
    try:
        listed = json.loads((base / "obsidian" / "obsidian.json").read_text("utf-8"))["vaults"].values()
        return sorted(v["path"] for v in listed if Path(v["path"]).is_dir())
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return []


def connect_notes(workspace: Path, folder: str | None, leave_out: list[str] | None) -> dict:
    """Remember which folder to read. Without one, use the installer's setting or say what was found."""
    load_profile(workspace)
    folder = (folder or "").strip().strip("\"'") or setting("JUMPSTART_NOTES")
    if not folder:
        return {"connected": False, "found": vaults()}
    path = Path(folder).expanduser().resolve()
    own, home = workspace.resolve(), Path.home().resolve()
    if not path.is_dir():
        raise ConnectionProblem(f"There is no folder at {path}.")
    if home.is_relative_to(path) or any(part.startswith(".") for part in path.parts):
        raise ConnectionProblem("That covers far more than notes. Choose the folder that holds only the notes.")
    if path.is_relative_to(own) or own.is_relative_to(path):
        raise ConnectionProblem("That overlaps the MyJumpStart folder. Notes put in its notes folder are read without connecting it.")
    before = settings(workspace).get("notes", {})
    if leave_out is None:  # connecting again must not bring back what the person left out
        leave_out = before.get("leave_out", []) if before.get("folder") == str(path) else []
    leave_out = [name.strip().strip("/\\").replace("\\", "/") for name in leave_out if name.strip()]
    skipped: set[str] = set()
    try:
        files = find(path, leave_out, skipped)
    except OSError as error:
        raise ConnectionProblem(f"{path} can't be read. The computer may need you to allow Claude to use that folder. {error}") from error
    unknown = [name for name in leave_out if name.lower() not in skipped]
    if unknown:
        raise ConnectionProblem(f"There is no folder called {', '.join(unknown)} to leave out, so nothing was connected. Check the name.")
    if not files:
        raise ConnectionProblem("There are no notes there that can be read. They need to be Markdown, text, Word or PDF files.")
    save_settings(workspace, "notes", {"folder": str(path), "leave_out": leave_out})
    return {"connected": True, "folder": str(path), "left_out": leave_out, "notes": len(files)}


# -- reading -----------------------------------------------------------------


def find(base: Path, leave_out: list[str] = [], skipped: set[str] | None = None) -> list[Path]:
    """Every note under a folder, without hidden folders, links that lead outside, or folders left out."""
    unwanted, found = {name.lower() for name in leave_out}, []

    def fail(error):
        if Path(error.filename or base) == base:
            raise error

    for here, folders, files in os.walk(base, onerror=fail):
        rel, keep = Path(here).relative_to(base), []
        for name in sorted(folders):
            matched = {name.lower(), (rel / name).as_posix().lower()} & unwanted
            if skipped is not None:
                skipped |= matched
            if not matched and not name.startswith("."):
                keep.append(name)
        folders[:] = keep
        for name in sorted(files):
            file = Path(here, name)
            if name.startswith((".", "~$")) or file.suffix.lower() not in TEXT_TYPES:
                continue
            if file.is_symlink() and not file.resolve().is_relative_to(base.resolve()):
                continue
            found.append(file)
        if len(found) > MAX_NOTES:
            raise ConnectionProblem(f"{base} holds more than {MAX_NOTES:,} files. Choose the folder that holds only the notes.")
    return found


def places(workspace: Path) -> list[tuple[str, str, Path, list[str]]]:
    """Where notes are: a key for ids, the name shown as the source, the folder, and what to leave out."""
    out = []
    if (workspace / "notes").is_dir():
        out.append(("own", "notes", workspace / "notes", []))
    chosen = settings(workspace).get("notes")
    if chosen:
        base = Path(chosen["folder"])
        out.append(("connected", base.name, base, chosen.get("leave_out", [])))
    return out


def gather(workspace: Path) -> list[tuple[str, str, Path, Path]]:
    found = []
    for key, label, base, leave_out in places(workspace):
        skipped: set[str] = set()
        found += [(key, label, base, file) for file in find(base, leave_out, skipped)]
        gone = [name for name in leave_out if name.lower() not in skipped]
        if gone:  # renamed, perhaps, and its notes must not slip in under the new name
            raise ConnectionProblem(f"The folder to leave out, {', '.join(gone)}, was renamed or removed. Connect the notes again and say what to leave out.")
    return found


def plain(name: str) -> str:
    """A name to compare: Macs can store an accented letter as two characters."""
    return unicodedata.normalize("NFC", name).lower()


def refresh(store: Store, workspace: Path, force: bool = False) -> list[str]:
    """Read the notes again if any was added, changed, moved or deleted. Returns what the person should know."""
    before = store.meta("notes", {})
    try:
        found = gather(workspace)
        seen = stamp([file for *_, file in found])
    except (OSError, ConnectionProblem) as error:
        return [f"The notes couldn't be refreshed, so they are as of {before.get('read', 'never')}. {error}"]
    if not force and seen == before.get("seen", stamp([])):
        return before.get("warnings", [])

    zone = ZoneInfo(load_profile(workspace).get("timezone", "America/New_York"))
    store.clear("notes")
    warnings, texts, notes = [], [], {}
    for key, label, base, file in newest(found):
        rel = file.relative_to(base).as_posix()
        try:
            if file.stat().st_size > MAX_SIZE:
                raise ValueError("it is over 5 MB")
            text = UNSEEN.sub("", read_document(file)).strip()
        except Exception as error:  # one bad note must not lose the rest
            warnings.append(f"Skipped the note {label}/{rel}: {error}")
            continue
        page = PAGE_ID.search(file.stem)
        name = PAGE_ID.sub("", file.stem)
        extra = {}
        live = LIVE.match(text) if is_live(key, rel) else None
        if live:
            text = "---\n" + text[live.end():]
            heading = re.search(r"^# (.+)", text, re.M)
            name, extra = heading[1] if heading else name, {"url": live[1]}
        front = FRONT.match(text)
        stated = re.search(r"^(?:date|created)\s*:\s*(.+)$", front[1], re.M | re.I) if front else None
        date = day(stated[1]) if stated else None
        changed = datetime.fromtimestamp(file.stat().st_mtime, zone).date().isoformat()
        id = store.put(f"note:{key}/{rel}", "note", name, date or day(file.stem), f"Notion: {name}" if live else f"{label}/{rel}", origin="notes",
                       **{"exported" if page and not live else "modified": changed}, **extra)
        if front:
            text = f"{front[1]}\n\n{text[front.end():]}".strip()
        for part in split_text(text) or [name]:  # an empty note can still be found by its name
            store.add_text(id, f"{name}\n{part}", origin="notes")
        texts.append((id, text))
        notes[(key, rel)] = (id, name, text)

    names = store.names()
    _links(store, notes, names)
    link_mentions(store, names, texts, origin="notes")
    store.set_meta("notes", {"seen": seen, "read": datetime.now(zone).isoformat(timespec="seconds"), "warnings": warnings})
    return warnings


LIVE = re.compile(r"\A---\nnotion: (\S*)\n")  # how notion.py starts each page it copies


def is_live(key: str, rel: str) -> bool:
    return key == "own" and f"notes/{rel}".startswith(notion.FOLDER + "/")


def newest(found: list[tuple]) -> list[tuple]:
    """Two Notion exports hold the same page twice. Only the newer copy counts, and the
    connection's copy counts before any export."""

    def rank(item):
        key, _, base, file = item
        return is_live(key, file.relative_to(base).as_posix()), file.stat().st_mtime_ns

    latest: dict[str, tuple] = {}
    for item in found:
        page = PAGE_ID.search(item[3].stem)
        key = page[1] if page else str(item[3])
        if key not in latest or rank(item) > rank(latest[key]):
            latest[key] = item
    return list(latest.values())


def _links(store: Store, notes: dict, names: dict[str, str]) -> None:
    """[[Name]] and links to another note's file or Notion page become links in the graph."""
    by_path = {(key, plain(rel)): id for (key, rel), (id, *_) in notes.items()}
    by_name: dict[str, str] = {}
    by_page: dict[str, str] = {}
    for (_, rel), (id, name, _) in notes.items():
        by_name.setdefault(plain(name), id)
        page = PAGE_ID.search(rel.removesuffix(".md"))
        if page:
            by_page[page[1]] = id
    for (key, rel), (id, _, text) in notes.items():
        for wiki, path in LINK.findall(text):
            if path:
                target = os.path.normpath(os.path.join(os.path.dirname(rel), unquote(path))).replace("\\", "/")
                other = by_path.get((key, plain(target)))
            else:
                wanted = re.sub(r"\.md$", "", plain(wiki.strip().rstrip("\\")))  # in a table, Obsidian writes [[Name\|shown]]
                other = (by_path.get((key, wanted + ".md")) or by_name.get(wanted.rpartition("/")[2]) or names.get(wanted))
            if other:
                store.link(id, "links to" if other.startswith("note:") else "mentions", other, origin="notes")
        for page in NOTION.findall(text):
            if page in by_page:
                store.link(id, "links to", by_page[page], origin="notes")


def day(text: str) -> str | None:
    found = DAY.search(text)
    try:
        return datetime.strptime(found[1], "%Y-%m-%d").date().isoformat() if found else None
    except ValueError:
        return None


def stamp(files: list[Path]) -> str:
    """Changes whenever a file is added, edited, renamed or removed."""
    seen = hashlib.sha256()
    for file in files:
        about = file.stat()
        seen.update(f"{file}\0{about.st_mtime_ns}\0{about.st_size}\n".encode("utf-8", "surrogateescape"))
    return seen.hexdigest()


IMPORTED = ("profile.json", "contacts.csv", "inbox", "slack", "calendar", "documents", "rfps")


def records_stamp(workspace: Path) -> str:
    """The same for the files the importer reads."""
    files: list[Path] = []
    for name in IMPORTED:
        path = workspace / name
        files += sorted(f for f in path.rglob("*") if f.is_file()) if path.is_dir() else [path] if path.is_file() else []
    return stamp(files)
