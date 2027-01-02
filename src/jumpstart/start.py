"""Setting up without a terminal: the workspace, the sample, dropped files and the skill guides."""

from __future__ import annotations

import csv
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from .ingest import CONTACT, TEXT_TYPES, ImportProblem, csv_text, load_profile, read_document

ROOT = Path(__file__).resolve().parents[2]
FOLDERS = ("inbox", "slack", "calendar", "documents", "rfps", "budgets", "social", "payroll", "notes")
DROP = "Add files here"
CALL = re.compile(r"\brf[piq]s?\b|requests? for (proposal|application|quot|information|qualification)|sources sought|"
                  r"invitations? (for|to) bid|requests? for bids?|\bnofo\b|notice of funding|grant (call|guidelines)|"
                  r"call for (proposals|applications)", re.I)
OURS = re.compile(r"\b(in )?response to\b|\bsubmitted (by|to)\b|\bprepared (by|for)\b|\bwe are pleased\b|\bour proposal\b", re.I)
MAX_UNZIPPED = 2_000_000_000


# -- the workspace -----------------------------------------------------------


def create(workspace: Path, name: str, domain: str | None = None, timezone: str | None = None, mission: str | None = None) -> dict:
    """Make the folders and profile, or update the profile of a workspace that has one. What isn't given stays as it was."""
    file = workspace / "profile.json"
    before = file.read_text("utf-8") if file.exists() else None
    for folder in (*FOLDERS, DROP):
        (workspace / folder).mkdir(parents=True, exist_ok=True)
    try:
        kept = json.loads(before) if before else {}
    except ValueError:
        kept = {}
    given = {"domain": None if domain is None else email_domain(domain), "timezone": timezone, "mission": mission}
    profile = {"domain": "", "timezone": "America/New_York", "mission": "", **kept, "name": name.strip(),
               **{key: value.strip() for key, value in given.items() if value is not None}}
    file.write_text(json.dumps(profile, indent=2) + "\n", "utf-8")
    try:
        return load_profile(workspace)
    except ImportProblem:
        if before is None:
            file.unlink()
        else:
            file.write_text(before, "utf-8")
        raise


def email_domain(text: str) -> str:
    """The domain in what the person gave: an email address, a website or the domain itself."""
    text = re.sub(r"^\w+://", "", text.strip().lower())
    return re.split(r"[/?#:]", text.rpartition("@")[2])[0].removeprefix("www.")


def tidy(picked: Path) -> Path:
    """Use a subfolder when the person picked a folder that already holds other things, such as Documents."""
    if (picked / "profile.json").exists() or not picked.is_dir():
        return picked
    busy = any(not item.name.startswith(".") and item.name != DROP for item in picked.iterdir())
    return picked / "MyJumpStart" if busy else picked


def sample_marker(workspace: Path) -> Path:
    return workspace / ".jumpstart" / "using-sample"


def current(workspace: Path) -> Path:
    """The person's own workspace, or the sample inside it while they are trying that."""
    return workspace / ".sample" if sample_marker(workspace).exists() else workspace


def use_sample(workspace: Path, on: bool) -> None:
    marker = sample_marker(workspace)
    if not on:
        marker.unlink(missing_ok=True)
        return
    if not (workspace / ".sample" / "profile.json").exists():
        shutil.copytree(ROOT / "sample" / "riverbend", workspace / ".sample", dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns(".jumpstart"))
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.touch()


def open_folder(workspace: Path) -> Path:
    folder = workspace / DROP
    folder.mkdir(parents=True, exist_ok=True)
    try:
        if sys.platform == "win32":
            os.startfile(folder)  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(folder)],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as error:
        raise ImportProblem(f"The folder couldn't be opened. Open it yourself: {folder}") from error
    return folder


# -- dropped files -----------------------------------------------------------


def sort_dropped(workspace: Path) -> tuple[dict[str, str], list[str]]:
    """Move what was dropped in 'Add files here' to the folder it belongs in. Nothing is overwritten."""
    moved, warnings = {}, []
    base = workspace / DROP
    for file in sorted(base.rglob("*")) if base.is_dir() else []:
        if not file.is_file() or file.is_symlink() or file.name.startswith((".", "~$")):
            continue
        try:
            target = unzip(workspace, file) if file.suffix.lower() == ".zip" else place(workspace, file)
        except (OSError, ValueError, csv.Error, zipfile.BadZipFile) as error:
            warnings.append(f"{file.name} is still in '{DROP}': {error}")
            continue
        moved[file.name] = target
    return moved, warnings


def place(workspace: Path, file: Path) -> str:
    kind = file.suffix.lower()
    if file.name.lower() in ("staff.csv", "timesheets.csv"):
        target = workspace / "payroll" / file.name.lower()
        if target.exists():
            raise ValueError(f"there is already a {target.name} in payroll. Replace that file yourself.")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(file, target)
        return f"payroll/{target.name}"
    if kind in (".mbox", ".eml"):
        folder = "inbox"
    elif kind == ".ics":
        folder = "calendar"
    elif kind in TEXT_TYPES:
        folder = "rfps" if is_call(file) else "documents"
    elif kind == ".csv":
        folder = csv_folder(file)
        if folder == "contacts.csv":
            if (workspace / folder).exists():
                raise ValueError("there is already a contacts.csv. Add the new people to that file.")
            shutil.move(file, workspace / folder)
            return folder
    else:
        raise ValueError(f"{kind or 'files without an ending'} can't be read yet. Try PDF, Word or CSV.")
    return move(file, workspace / folder).relative_to(workspace).as_posix()


def is_call(file: Path) -> bool:
    """An RFP or grant call, by its name or by how it opens. A past proposal also names the call it answers."""
    if CALL.search(re.sub(r"[_-]+", " ", file.stem)):
        return True
    try:
        opening = " ".join(read_document(file)[:3000].split())[:400]
    except Exception:  # the import explains files it can't read
        return False
    return bool(CALL.search(opening)) and not OURS.search(opening)


def csv_folder(file: Path) -> str:
    heads = {h.strip().lower() for h in next(csv.reader(io.StringIO(csv_text(file), newline="")), [])}
    if heads & set(CONTACT["email"]) and heads & {*CONTACT["name"], "first name"}:
        return "contacts.csv"
    if {"category", "requested"} <= heads:
        return "budgets"
    if heads & {"platform", "impressions", "reach", "views", "engagements", "likes", "permalink"}:
        return "social"
    raise ValueError("I can't tell what this list is. Move it to budgets, social or payroll yourself.")


def move(file: Path, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    target = unused(folder / file.name)
    shutil.move(file, target)
    return target


def unused(target: Path) -> Path:
    first, number = target, 2
    while target.exists():
        target = first.with_name(f"{first.stem} {number}{first.suffix}")
        number += 1
    return target


def unzip(workspace: Path, file: Path) -> str:
    """Take the mail and calendars out of a Google Takeout, the channels out of a Slack export, or the pages out of a
    Notion export or another zip of Markdown notes."""
    with zipfile.ZipFile(file) as archive:
        items = [i for i in archive.infolist() if not i.is_dir()]
        if sum(i.file_size for i in items) > MAX_UNZIPPED:
            raise ValueError("it is too large. Export fewer months or labels.")
        notes = False
        slack = "users.json" in {i.filename for i in items}
        if slack:
            if (workspace / "slack" / "users.json").exists():
                raise ValueError("Slack messages are already here. Clear the slack folder first to replace them.")
            wanted = [i for i in items if i.filename in ("users.json", "channels.json")
                      or re.fullmatch(r"[\w-][\w.-]*/[\w-]+\.json", i.filename)]
        else:
            wanted = [i for i in items if i.filename.lower().endswith((".mbox", ".ics"))]
        if not wanted and unzip_notes(workspace, archive, items, file.stem):
            wanted, notes = [], True
        elif not wanted:
            raise ValueError("it has no mail, calendar, notes or Slack export inside. Unzip it and add the files you need.")
        for item in wanted:
            path = PurePosixPath(item.filename)
            if slack:
                target = workspace.joinpath("slack", *path.parts)
            else:
                folder = workspace / ("inbox" if path.suffix.lower() == ".mbox" else "calendar")
                target = unused(folder / f"{file.stem} {path.name}")
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(item) as source, target.open("wb") as out:
                shutil.copyfileobj(source, out)
    file.unlink()
    return "slack" if slack else "notes" if notes else "inbox and calendar"


def unzip_notes(workspace: Path, archive: zipfile.ZipFile, items: list[zipfile.ZipInfo], name: str) -> int:
    """Put the Markdown pages in their own folder under notes. Notion packs a large export as zips inside the zip."""
    folder, count = unused(workspace / "notes" / name), 0
    for item in items:
        # Names Windows can't store are changed, and a path can't climb out of the folder.
        parts = [re.sub(r'[<>:"|?*\\\x00-\x1f]', "_", p) for p in PurePosixPath(item.filename).parts if p not in ("..", "/")]
        if any(p.startswith((".", "__MACOSX")) for p in parts):
            continue
        if item.filename.lower().endswith(".md"):
            target = folder.joinpath(*parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(item) as source, target.open("wb") as out:
                shutil.copyfileobj(source, out)
            count += 1
        elif re.search(r"(^|/)ExportBlock-[^/]*\.zip$", item.filename):
            with tempfile.TemporaryFile() as inner:
                with archive.open(item) as source:
                    shutil.copyfileobj(source, inner)
                with zipfile.ZipFile(inner) as part:
                    pages = [i for i in part.infolist() if not i.is_dir()]
                    if sum(i.file_size for i in pages) > MAX_UNZIPPED:
                        raise ValueError("it is too large. Export fewer pages.")
                    count += unzip_notes(workspace, part, [i for i in pages if i.filename.lower().endswith(".md")], name)
    return count


# -- guides ------------------------------------------------------------------


def guide(job: str) -> str:
    """A skill's instructions, for assistants that can't load skills themselves."""
    if job == "30-day-plan":
        return (ROOT / "docs" / "accelerator.md").read_text("utf-8")
    text = (ROOT / "skills" / job / "SKILL.md").read_text("utf-8").split("---", 2)[2].strip()
    if job == "connect-sources":
        text += "\n\n" + (ROOT / "docs" / "connect.md").read_text("utf-8")
    return text
