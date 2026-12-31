"""A live, read-only connection to Notion.

The person makes their own Notion connection and picks, in Notion, which pages
it may see. Each of those pages becomes a Markdown file in the workspace, where
notes.py reads it like any other note. Only pages edited since the last copy are
fetched, so a lookup can check for edits without a long wait.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

from .connect import ConnectionProblem, fetch, load_secret, save_settings, settings
from .ingest import load_profile

API = "https://api.notion.com/v1"
VERSION = "2026-03-11"  # Notion keeps each dated version working as it was
FOLDER = "notes/notion-connection"
INDEX = ".pages.json"  # what was copied and when each page had last been edited
MAX_PAGES = 5000
LONGEST = 100  # seconds one sync may spend, so the assistant doesn't give up on it
QUICK = 8  # seconds one lookup may spend
EVERY = timedelta(minutes=5)
ONE_AT_A_TIME = threading.Lock()
GIVE_UP = 3  # pages in a row that fail mean Notion is down, not that the pages are odd
clock = time.monotonic


class PageProblem(ConnectionProblem):
    """One page can't be read. The others may be fine."""


class Notion:
    def __init__(self, workspace: Path, session=None, patient: bool = True):
        self.folder, self.patient = workspace / FOLDER, patient
        self.session = session or requests.Session()
        self.session.headers.update({"Authorization": "Bearer " + load_secret(workspace, "notion")["token"],
                                     "Notion-Version": VERSION})
        try:
            self.index = json.loads((self.folder / INDEX).read_text("utf-8"))
        except (OSError, ValueError):
            self.index = {}
        self.pages: dict[str, dict] = self.index.setdefault("pages", {})

    # -- asking Notion -----------------------------------------------------

    def call(self, path: str, body: dict | None = None, missing_ok: bool = False) -> dict | None:
        """The only POST is Notion's search, which reads."""
        reply = fetch(self.session, f"{API}/{path}", tries=5 if self.patient else 1, body=body,
                      timeout=60 if self.patient else 5)
        if reply.status_code == 404 and missing_ok:
            return None
        try:
            data = reply.json()
        except ValueError:
            data = {}
        if reply.status_code >= 400:
            hint = {401: "The token isn't valid. Copy it again from the connection's Configuration tab in Notion into MyJumpStart's settings.",
                    403: "The connection needs the Read content capability. Turn it on in Notion.",
                    429: "Notion asked for a pause. Try again in a few minutes."}.get(reply.status_code, data.get("message", ""))
            kind = PageProblem if path.startswith("pages/") and reply.status_code not in (401, 403, 429) else ConnectionProblem
            raise kind(f"Notion refused a request (status {reply.status_code}). {hint}".strip())
        return data

    def shared(self):
        """Every page the connection may see, the last edited first, then a mark if Notion couldn't list them all."""
        cursor = None
        while True:
            data = self.call("search", {"filter": {"property": "object", "value": "page"}, "page_size": 100,
                                        "sort": {"timestamp": "last_edited_time", "direction": "descending"},
                                        **({"start_cursor": cursor} if cursor else {})})
            for page in data.get("results", []):
                if page.get("object") == "page" and page.get("last_edited_time") and not gone(page):
                    yield page
            if (data.get("request_status") or {}).get("type") == "incomplete":
                yield None
            cursor = data.get("next_cursor") if data.get("has_more") else None
            if not cursor:
                return

    # -- keeping the copies ------------------------------------------------

    def pull(self, chosen: dict | None = None) -> dict:
        """Copy every shared page that is new or edited, and remove those no longer shared."""
        with ONE_AT_A_TIME:
            started, listed, whole = clock(), {}, True
            for page in self.shared():
                if page is None or len(listed) >= MAX_PAGES:
                    whole = False
                    break
                listed[plain_id(page["id"])] = page
            left, failed, warnings = 0, 0, []
            try:
                for id, page in listed.items():
                    if self.current(id, page):
                        continue
                    if clock() - started > LONGEST:
                        left += 1
                        continue
                    try:
                        warnings += self.copy(id, page)
                        failed = 0
                    except (PageProblem, OSError) as problem:
                        failed += 1
                        if failed == GIVE_UP:
                            raise ConnectionProblem(str(problem)) from problem
                        warnings.append(f"Skipped the Notion page {title_of(page)}. {problem}")
                if whole:
                    for id in [i for i in self.pages if i not in listed]:
                        # Notion's search can miss a page for a while, so ask about the page itself before deleting its copy.
                        try:
                            page = self.call(f"pages/{id}", missing_ok=True)
                        except PageProblem:
                            continue  # unsure, so its copy stays
                        if page is None or gone(page):
                            self.forget(id)
                else:
                    warnings.append("Notion listed only some of the shared pages, so older ones may be missing. Share fewer pages with the connection.")
                self.index.pop("problem", None)
                self.index["behind"] = left > 0
            finally:
                self.save()
            if left:
                warnings.append(f"{left} Notion pages are still to be copied. Call sync again to continue.")
            return {"pages": len(self.pages), "left": left, "warnings": warnings}

    def pull_recent(self) -> None:
        """Copy only what was edited since the last look. The list starts with the last edited, so one request is often enough."""
        started, behind = clock(), self.index.get("behind", False)  # behind: the last look stopped partway
        failed = 0
        try:
            for page in self.shared():
                id = plain_id(page["id"]) if page else ""
                if page and self.current(id, page):
                    if behind:
                        continue
                    break  # everything after it is older
                if not page or clock() - started > QUICK:
                    return
                self.index["behind"] = True
                try:
                    self.copy(id, page)
                    failed = 0
                except (PageProblem, OSError) as problem:  # the next sync names it
                    failed += 1
                    if failed == GIVE_UP:
                        raise ConnectionProblem(str(problem)) from problem
            self.index["behind"] = False
        finally:
            self.save()

    def current(self, id: str, page: dict) -> bool:
        kept = self.pages.get(id)
        return bool(kept and kept["edited"] == page["last_edited_time"] and (self.folder / kept["file"]).exists())

    def copy(self, id: str, page: dict) -> list[str]:
        asked = datetime.now(timezone.utc)
        content = self.call(f"pages/{id}/markdown", missing_ok=True)
        if content is None:  # no longer shared
            self.forget(id)
            return []
        title = title_of(page)
        details = [f"notion: {page.get('url', '')}", *properties(page)]
        text = "---\n" + "\n".join(details) + f"\n---\n# {title}\n\n{readable(content.get('markdown', ''))}\n"
        safe = re.sub(r"[^\w .()-]", "_", title).strip(" .") or "Untitled"
        safe = safe[:80].encode()[:150].decode(errors="ignore")  # a file name holds 255 bytes, and most alphabets use 2 or 3 a letter
        name = f"{safe} {id}.md"
        before = self.pages.get(id)
        if before and before["file"] != name:
            self.forget(id)
        self.folder.mkdir(parents=True, exist_ok=True)
        file = self.folder / name
        file.write_text(text, "utf-8")
        edited = datetime.fromisoformat(page["last_edited_time"].replace("Z", "+00:00"))
        os.utime(file, (edited.timestamp(), edited.timestamp()))
        # Notion rounds this time to the minute, so a page edited just now is fetched once more next time.
        settled = asked - edited > timedelta(minutes=2)
        self.pages[id] = {"file": name, "edited": page["last_edited_time"] if settled else ""}
        return [f"The Notion page {title} is too long for Notion to send whole, so its end is missing."] if content.get("truncated") else []

    def forget(self, id: str) -> None:
        kept = self.pages.pop(id, None)
        if kept:
            (self.folder / kept["file"]).unlink(missing_ok=True)

    def save(self) -> None:
        self.index["checked"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        save_index(self.folder, self.index)


def save_index(folder: Path, index: dict) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    new = folder / (INDEX + ".new")
    new.write_text(json.dumps(index), "utf-8")
    new.replace(folder / INDEX)


def check(workspace: Path) -> list[str]:
    """Before a lookup: take in recent edits, at most every five minutes. A failure keeps the copies and says so."""
    if "notion" not in settings(workspace) or not ONE_AT_A_TIME.acquire(blocking=False):  # a sync is already doing it
        return []
    try:
        file = workspace / FOLDER / INDEX
        try:
            index = json.loads(file.read_text("utf-8"))
        except (OSError, ValueError):
            index = {}
        if not index.get("checked"):  # the first copy can be long, so it waits for a sync
            return ["Notion is connected but its pages haven't been copied yet. Call sync."]
        if datetime.now(timezone.utc) - datetime.fromisoformat(index["checked"]) < EVERY:
            return [index["problem"]] if index.get("problem") else []
        try:
            looked = Notion(workspace, patient=False)
            looked.index.pop("problem", None)
            looked.pull_recent()
            return []
        except (ConnectionProblem, OSError) as error:
            problem = f"Notion couldn't be checked for new edits, so its last copy was used. {error}"
            index = json.loads(file.read_text("utf-8"))  # it may have copied some pages first
            save_index(workspace / FOLDER, {**index, "problem": problem, "checked": datetime.now(timezone.utc).isoformat(timespec="seconds")})
            return [problem]
    finally:
        ONE_AT_A_TIME.release()


def connect_notion(workspace: Path) -> dict:
    load_profile(workspace)
    if "notion" not in settings(workspace) and (workspace / FOLDER).exists():
        raise ConnectionProblem(f"There is already a folder at {FOLDER}, and connecting would replace it. Move it somewhere else first.")
    try:
        load_secret(workspace, "notion")
    except ConnectionProblem:
        raise ConnectionProblem("There is no Notion token yet. Open MyJumpStart's settings in Claude and paste it under "
                                "Notion token, not in chat. The connect-sources guide says how to get one.") from None
    notion = Notion(workspace)
    name = (notion.call("users/me").get("bot") or {}).get("workspace_name") or "Notion"
    first = [page_title for page_title, _ in zip((title_of(p) for p in notion.shared() if p), range(10))]
    if not first:
        raise ConnectionProblem("The token works, but the connection can't see any pages yet. In Notion's developer portal, open the "
                                "connection, choose Content access, then Edit access, and pick the pages. Pages inside them are included.")
    save_settings(workspace, "notion", {"workspace": name})
    return {"workspace": name, "last_edited_pages": first}


# -- reading what Notion sends -----------------------------------------------


def plain_id(id: str) -> str:
    found = re.fullmatch(r"[0-9a-f]{32}", id.replace("-", "").lower())
    if not found:
        raise ConnectionProblem("Notion sent a page id that can't be read.")
    return found[0]


def gone(page: dict) -> bool:
    return bool(page.get("in_trash") or page.get("is_archived") or page.get("archived"))


def rich(parts) -> str:
    return " ".join("".join(p.get("plain_text", "") for p in parts or []).split())


def title_of(page: dict) -> str:
    return next((rich(p.get("title")) for p in (page.get("properties") or {}).values() if p.get("type") == "title"), "") or "Untitled"


def properties(page: dict) -> list[str]:
    """The columns of a database entry, such as its status, owner and due date, one line each."""
    out = []
    for name, value in (page.get("properties") or {}).items():
        text = " ".join(shown(value).split())
        if text:
            out.append(f"{' '.join(name.split())}: {text}")
    return out


def shown(value) -> str:
    if not isinstance(value, dict):
        return "" if value is None else str(value)
    kind = value.get("type")
    inside = value.get(kind)
    if kind in (None, "title", "files", "created_by", "last_edited_by", "created_time", "last_edited_time", "button") or inside is None or inside is False or inside in ("", []):
        return ""
    if kind == "rich_text":
        return rich(inside)
    if kind in ("select", "status"):
        return inside.get("name", "")
    if kind in ("multi_select", "people"):
        return ", ".join(x["name"] for x in inside if x.get("name"))
    if kind == "date":
        return inside["start"] + (f" to {inside['end']}" if inside.get("end") else "")
    if kind == "relation":  # as links, so they join the two pages in the graph
        return " ".join(f"https://www.notion.so/{plain_id(x['id'])}" for x in inside)
    if kind == "checkbox":
        return "yes"
    if kind == "unique_id":
        number = inside.get("number")
        return "" if number is None else f"{inside['prefix']}-{number}" if inside.get("prefix") else str(number)
    if kind in ("formula", "rollup"):  # a value with a type of its own
        return shown(inside)
    if kind == "array":  # a rollup of several entries, which can be titles
        return ", ".join(filter(None, (rich(x.get("title")) if x.get("type") == "title" else shown(x) for x in inside)))
    if kind in ("place", "verification"):
        return inside.get("name") or inside.get("state") or ""
    return str(inside) if isinstance(inside, (str, int, float)) else ""


TAGS = ("page|database|data-source|mention-[a-z-]+|synced_block(?:_reference)?|file|pdf|audio|video|details|summary|callout|table|"
        "colgroup|col|tr|td|th|columns?|span|unknown|empty-block|table_of_contents|meeting-notes|notes|transcript|br")


def readable(text: str) -> str:
    """Notion's Markdown without its layout tags. File addresses go too: they are temporary keys to private files."""
    code = re.split(r"(^\s*```.*?^\s*```\s*?$)", text, flags=re.M | re.S)
    return "".join(part if number % 2 else tidy(part) for number, part in enumerate(code)).strip()


def tidy(text: str) -> str:
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r'<(page|database|mention-page|mention-database)\b[^>]*?url="([^"]*)"[^>]*>(.*?)</\1>', r"[\3](\2)", text, flags=re.S)
    text = re.sub(r'<mention-date\b([^>]*)>', lambda m: " to ".join(re.findall(r'(?:start|end)="([^"]+)"', m[1])), text)
    text = re.sub(r"</t[dh]>\s*", " | ", text)
    text = re.sub(rf"</?(?:{TAGS})(?:\s[^>]*)?/?>", "", text)
    text = re.sub(r'[ \t]*(?<!\\)\{(?:color|toggle)="[^}]*\}', "", text)
    # Notion puts a backslash before these characters, except in code.
    return re.sub(r"(?<!\\)`[^`\n]*`|\\([\\*~`$\[\]<>{}|^])", lambda m: m[1] or m[0], text)
