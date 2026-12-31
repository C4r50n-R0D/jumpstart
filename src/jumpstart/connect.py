"""Live, read-only connections to Slack and Google Workspace. Notion has its own file, notion.py.

Each pull writes ordinary files into the workspace, in the same formats as a
manual export, so there is one way into the graph and people can see exactly
what was copied:

  slack/                     the layout of Slack's own export
  inbox/google/              one .eml per message, attachments removed
  calendar/google.ics
  documents/google-drive/    files from the chosen Drive folders
  rfps/google-drive/

What to copy is a choice kept in connections.json. Sign-in tokens are kept
outside the workspace, because workspaces get shared and backed up.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
from base64 import urlsafe_b64decode
from datetime import date, datetime, timedelta, timezone
from email import message_from_bytes
from email.message import EmailMessage
from pathlib import Path

import icalendar
import requests

from .ingest import load_profile, mail_text

GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
CALENDAR = "https://www.googleapis.com/calendar/v3/calendars"
DRIVE = "https://www.googleapis.com/drive/v3/files"
SCOPES = {
    "mail_labels": "https://www.googleapis.com/auth/gmail.readonly",
    "calendars": "https://www.googleapis.com/auth/calendar.readonly",
    "drive_folders": "https://www.googleapis.com/auth/drive.readonly",
    "rfp_folders": "https://www.googleapis.com/auth/drive.readonly",
}
OWNED = {
    "slack": ("slack",),
    "google": ("inbox/google", "calendar/google.ics", "documents/google-drive", "rfps/google-drive"),
    "notion": ("notes/notion-connection",),
    "notes": (),  # read where they are, so there are no copies to delete
}
MAX_MESSAGES = 3000
MAX_FILE = 20_000_000
KEEP_HEADERS = ("From", "To", "Cc", "Date", "Subject", "Message-ID", "In-Reply-To", "References",
                "List-Id", "List-Unsubscribe", "Auto-Submitted", "X-Autoreply", "Precedence")


class ConnectionProblem(Exception):
    """A connection failed; the message says what to do."""


# -- settings and secrets ----------------------------------------------------


def settings(workspace: Path) -> dict:
    file = workspace / "connections.json"
    if not file.exists():
        return {}
    try:
        return json.loads(file.read_text("utf-8"))
    except ValueError as error:
        raise ConnectionProblem(f"connections.json can't be read: {error}") from error


def save_settings(workspace: Path, name: str, value: dict | None) -> None:
    current = settings(workspace)
    if value is None:
        current.pop(name, None)
    else:
        current[name] = value
    (workspace / "connections.json").write_text(json.dumps(current, indent=2) + "\n", "utf-8")


def secret_file(workspace: Path, name: str) -> Path:
    base = Path(os.environ.get("JUMPSTART_SECRETS", "~/.config/jumpstart")).expanduser()
    return base / hashlib.sha256(str(workspace.resolve()).encode()).hexdigest()[:16] / f"{name}.json"


def setting(name: str) -> str:
    """A value from the installer's settings screen. One left blank can arrive as an unfilled ${placeholder}."""
    value = os.environ.get(name, "").strip()
    return "" if value.startswith("${") else value


def save_secret(workspace: Path, name: str, value: dict) -> None:
    file = secret_file(workspace, name)
    file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor = os.open(file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w") as handle:
        json.dump(value, handle)


def load_secret(workspace: Path, name: str) -> dict:
    if name in ("slack", "notion") and setting(f"JUMPSTART_{name.upper()}_TOKEN"):
        return {"token": setting(f"JUMPSTART_{name.upper()}_TOKEN")}
    file = secret_file(workspace, name)
    if not file.exists():
        raise ConnectionProblem(f"Not signed in to {name.title()}. Connect {name.title()} again.")
    return json.loads(file.read_text())


def disconnect(workspace: Path, name: str) -> None:
    """Forget the sign-in and delete everything the connection copied."""
    if name not in settings(workspace) and not secret_file(workspace, name).exists():
        raise ConnectionProblem(f"{name.title()} isn't connected. Any {name.title()} files here were added by hand, so they were left alone.")
    secret_file(workspace, name).unlink(missing_ok=True)
    for owned in OWNED[name]:
        path = workspace / owned
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink(missing_ok=True)
    save_settings(workspace, name, None)


def fetch(session, url: str, params: dict | None = None, tries: int = 5, body: dict | None = None, timeout: int = 60):
    """GET, or POST a search, with patience for rate limits and brief outages."""
    for attempt in range(tries):
        try:
            reply = session.get(url, params=params, timeout=timeout) if body is None else session.post(url, json=body, timeout=timeout)
        except requests.RequestException as error:
            if attempt == tries - 1:
                raise ConnectionProblem(f"No connection to {url.split('/')[2]}: {type(error).__name__}") from error
            time.sleep(2**attempt)
            continue
        if reply.status_code == 429 or reply.status_code >= 500:
            if attempt < tries - 1:
                asked = reply.headers.get("Retry-After", "")
                time.sleep(min(int(asked) if asked.isdigit() else 2**attempt, 60))
                continue
        return reply
    return reply


# -- Slack -------------------------------------------------------------------


class Slack:
    def __init__(self, workspace: Path, session=None):
        self.workspace = workspace
        self.session = session or requests.Session()
        self.session.headers["Authorization"] = "Bearer " + load_secret(workspace, "slack")["token"]

    def call(self, method: str, **params) -> dict:
        reply = fetch(self.session, f"https://slack.com/api/{method}", params)
        try:
            data = reply.json()
        except ValueError:
            raise ConnectionProblem(f"Slack answered with status {reply.status_code}.") from None
        if not data.get("ok"):
            error = data.get("error", "unknown error")
            hint = {
                "invalid_auth": "The token isn't valid. Check it in the extension's settings, or connect Slack again.",
                "token_revoked": "The token was revoked. Make a new one and connect Slack again.",
                "missing_scope": f"The Slack app needs the permission {data.get('needed', '')}.",
                "not_in_channel": "The app isn't in that channel. In Slack, type /invite and the app's name there.",
            }.get(error, "")
            raise ConnectionProblem(f"Slack refused {method}: {error}. {hint}".strip())
        return data

    def pages(self, method: str, key: str, **params):
        cursor = ""
        while True:
            data = self.call(method, **params, **({"cursor": cursor} if cursor else {}))
            yield from data.get(key, [])
            cursor = (data.get("response_metadata") or {}).get("next_cursor", "")
            if not cursor:
                return

    def pull(self, chosen: dict) -> dict:
        kinds = "public_channel,private_channel" if chosen.get("private") else "public_channel"
        channels = {c["name"]: c for c in self.pages("conversations.list", "channels", types=kinds,
                                                     exclude_archived="true", limit=200)}
        users = [{"id": u["id"], "name": u.get("name", ""), "is_bot": u.get("is_bot", False),
                  "profile": {k: u.get("profile", {}).get(k, "") for k in ("real_name", "email")}}
                 for u in self.pages("users.list", "members", limit=200)]
        oldest = (datetime.now(timezone.utc) - timedelta(days=chosen.get("days", 90))).timestamp()
        warnings, days, saved = [], {}, []
        for name in chosen["channels"]:
            channel = channels.get(name)
            if not channel:
                warnings.append(f"Slack channel #{name} wasn't found, or the app can't see it.")
                continue
            try:
                found = {}
                for post in self.pages("conversations.history", "messages", channel=channel["id"],
                                       oldest=f"{oldest:.6f}", limit=200):
                    found[post["ts"]] = post
                    if post.get("reply_count"):
                        for reply in self.pages("conversations.replies", "messages", channel=channel["id"],
                                                ts=post["ts"], limit=200):
                            found[reply["ts"]] = reply
            except ConnectionProblem as problem:
                warnings.append(f"#{name}: {problem}")
                continue
            saved.append({"id": channel["id"], "name": name})
            for post in found.values():
                keep = {k: post[k] for k in ("type", "subtype", "user", "text", "ts", "thread_ts") if k in post}
                day = datetime.fromtimestamp(float(post["ts"]), timezone.utc).date().isoformat()
                days.setdefault((name, day), []).append(keep)
        if chosen["channels"] and not saved:
            raise ConnectionProblem(" ".join(warnings))
        # Everything arrived, so it is safe to replace the last copy.
        target = self.workspace / "slack"
        if target.exists():
            shutil.rmtree(target)
        target.mkdir()
        (target / "channels.json").write_text(json.dumps(saved), "utf-8")
        (target / "users.json").write_text(json.dumps(users), "utf-8")
        for (name, day), posts in days.items():
            folder = target / re.sub(r"[^\w-]", "_", name)
            folder.mkdir(exist_ok=True)
            posts.sort(key=lambda p: float(p["ts"]))
            (folder / f"{day}.json").write_text(json.dumps(posts), "utf-8")
        return {"messages": sum(map(len, days.values())), "warnings": warnings}


def connect_slack(workspace: Path, channels: list[str], days: int, private: bool) -> str:
    load_profile(workspace)
    chosen = [c.strip().lstrip("#") for c in channels if c.strip()]
    if not chosen:
        raise ConnectionProblem("Choose at least one channel.")
    if "slack" not in settings(workspace) and (workspace / "slack" / "users.json").exists():
        raise ConnectionProblem("The slack folder holds an export that was added by hand, and connecting would replace it. "
                                "Move that folder somewhere else first, then connect.")
    try:
        load_secret(workspace, "slack")
    except ConnectionProblem:
        raise ConnectionProblem("There is no Slack token yet. Open MyJumpStart's settings in Claude and "
                                "paste it under Slack bot token, not in chat.") from None
    team = Slack(workspace).call("auth.test").get("team", "")
    save_settings(workspace, "slack", {"channels": chosen, "days": days, "private": private})
    return team


# -- Google ------------------------------------------------------------------


def google_scopes(chosen: dict) -> list[str]:
    """Only the permissions the chosen sources need."""
    return sorted({scope for key, scope in SCOPES.items() if chosen.get(key)})


def google_sign_in(workspace: Path, client_file: Path, chosen: dict) -> None:
    from google_auth_oauthlib.flow import InstalledAppFlow, WSGITimeoutError

    try:
        flow = InstalledAppFlow.from_client_secrets_file(str(client_file), google_scopes(chosen))
    except ValueError as error:
        raise ConnectionProblem("That isn't a Google client file for a Desktop app. See docs/connect.md.") from error
    # No printed prompt: standard output carries the MCP messages.
    try:
        credentials = flow.run_local_server(host="127.0.0.1", port=0, authorization_prompt_message="",
                                            timeout_seconds=180, access_type="offline", prompt="consent")
    except (WSGITimeoutError, AttributeError) as error:  # older versions raise AttributeError on a timeout
        raise ConnectionProblem("Nobody finished the Google sign-in within three minutes. Try again.") from error
    except Exception as error:
        raise ConnectionProblem(f"Google sign-in didn't finish: {error}") from error
    save_secret(workspace, "google", json.loads(credentials.to_json()))


def connect_google(workspace: Path, client: Path | None, chosen: dict) -> None:
    load_profile(workspace)
    for key in ("drive_folders", "rfp_folders"):  # a pasted folder link works as well as its id
        chosen[key] = [re.sub(r"^.*/folders/([\w-]+).*$", r"\1", f.strip()) for f in chosen[key]]
    if not google_scopes(chosen):
        raise ConnectionProblem("Choose at least one mail label, calendar or Drive folder.")
    client = client or Path(setting("JUMPSTART_GOOGLE_CLIENT") or "missing")
    if not client.is_file():
        raise ConnectionProblem("There is no Google client file yet. Open MyJumpStart's settings in "
                                "Claude and add it under Google client file. The connect-sources guide says how to get one.")
    google_sign_in(workspace, client, chosen)
    save_settings(workspace, "google", chosen)


def google_session(workspace: Path):
    from google.auth.exceptions import RefreshError
    from google.auth.transport.requests import AuthorizedSession, Request
    from google.oauth2.credentials import Credentials

    credentials = Credentials.from_authorized_user_info(load_secret(workspace, "google"))
    if not credentials.valid:
        try:
            credentials.refresh(Request())
        except RefreshError as error:
            raise ConnectionProblem("Google sign-in has expired or was removed. Connect Google again.") from error
        save_secret(workspace, "google", json.loads(credentials.to_json()))
    return AuthorizedSession(credentials)


class Google:
    def __init__(self, workspace: Path, session=None):
        self.workspace = workspace
        self.session = session or google_session(workspace)

    def get(self, url: str, **params):
        reply = fetch(self.session, url, params)
        if reply.status_code >= 400:
            try:
                reason = reply.json()["error"]["message"]
            except (ValueError, KeyError, TypeError):
                reason = f"status {reply.status_code}"
            raise ConnectionProblem(f"Google refused a request: {reason}")
        return reply

    def pages(self, url: str, key: str, **params):
        token = ""
        while True:
            data = self.get(url, **params, **({"pageToken": token} if token else {})).json()
            yield from data.get(key, [])
            token = data.get("nextPageToken", "")
            if not token:
                return

    def pull(self, chosen: dict) -> dict:
        result: dict = {"warnings": []}
        jobs = (("mail_labels", "mail", self.mail), ("calendars", "events", self.calendar),
                ("drive_folders", "documents", lambda c: self.drive(c["drive_folders"], "documents", result)),
                ("rfp_folders", "rfps", lambda c: self.drive(c["rfp_folders"], "rfps", result)))
        for key, label, job in jobs:
            if chosen.get(key):
                try:
                    result[label] = job(chosen)
                except ConnectionProblem as problem:
                    result["warnings"].append(f"Google {label}: {problem} The last copy was kept.")
        return result

    def mail(self, chosen: dict) -> int:
        labels = {x["name"].lower(): x["id"] for x in self.get(f"{GMAIL}/labels").json().get("labels", [])}
        wanted: dict[str, None] = {}
        recent = f"newer_than:{int(chosen.get('days', 180))}d"
        threads = set()
        for name in chosen["mail_labels"]:
            if name.lower() not in labels:
                raise ConnectionProblem(f"There is no Gmail label called {name!r}.")
            for item in self.pages(f"{GMAIL}/messages", "messages", labelIds=labels[name.lower()],
                                   q=recent, maxResults=500):
                wanted[item["id"]] = None
                threads.add(item.get("threadId"))
                if len(wanted) >= MAX_MESSAGES:
                    break
        # Gmail doesn't label a reply you send, so without these an answered conversation would look unanswered.
        if wanted:
            for item in self.pages(f"{GMAIL}/messages", "messages", labelIds="SENT", q=recent, maxResults=500):
                if item.get("threadId") and item["threadId"] in threads:
                    wanted[item["id"]] = None
        folder = self.workspace / "inbox" / "google"
        folder.mkdir(parents=True, exist_ok=True)
        for id in wanted:
            file = folder / f"{safe(id)}.eml"
            if not file.exists():
                raw = self.get(f"{GMAIL}/messages/{id}", format="raw").json()["raw"]
                file.write_bytes(light_mail(urlsafe_b64decode(raw + "=" * (-len(raw) % 4))))
        prune(folder, {f"{safe(id)}.eml" for id in wanted})
        return len(wanted)

    def calendar(self, chosen: dict) -> int:
        out, count = icalendar.Calendar(), 0
        out.add("prodid", "-//MyJumpStart//EN")
        out.add("version", "2.0")
        now = datetime.now(timezone.utc)
        for calendar in chosen["calendars"]:
            url = f"{CALENDAR}/{requests.utils.quote(calendar, safe='')}/events"
            for item in self.pages(url, "items", singleEvents="true", maxResults=2500,
                                   timeMin=(now - timedelta(days=180)).isoformat(),
                                   timeMax=(now + timedelta(days=365)).isoformat()):
                if item.get("status") == "cancelled" or "start" not in item:
                    continue
                event = icalendar.Event()
                event.add("uid", item["id"])
                event.add("summary", item.get("summary", "(untitled)"))
                event.add("description", item.get("description", ""))
                event.add("location", item.get("location", ""))
                event.add("dtstart", google_time(item["start"]))
                event.add("dtend", google_time(item.get("end") or item["start"]))
                for guest in item.get("attendees", []):
                    if guest.get("email") and not guest.get("resource"):
                        address = icalendar.vCalAddress("mailto:" + guest["email"])
                        if guest.get("displayName"):
                            address.params["CN"] = guest["displayName"]
                        event.add("attendee", address, encode=0)
                out.add_component(event)
                count += 1
        file = self.workspace / "calendar" / "google.ics"
        file.parent.mkdir(exist_ok=True)
        file.write_bytes(out.to_ical())
        return count

    def drive(self, folders: list[str], kind: str, result: dict) -> int:
        target, keep = self.workspace / kind / "google-drive", set()
        queue, seen = [(f, 0) for f in folders], set()
        while queue:
            folder, depth = queue.pop()
            if folder in seen or depth > 5:
                continue
            seen.add(folder)
            for item in self.pages(DRIVE, "files", q=f"'{safe(folder)}' in parents and trashed = false",
                                   fields="nextPageToken,files(id,name,mimeType,modifiedTime,size)", pageSize=500,
                                   supportsAllDrives="true", includeItemsFromAllDrives="true"):
                if item["mimeType"] == "application/vnd.google-apps.folder":
                    queue.append((item["id"], depth + 1))
                    continue
                export, suffix = drive_format(item)
                if not suffix:
                    result["warnings"].append(f"Skipped {item['name']} in Drive: this file type isn't supported yet.")
                    continue
                if int(item.get("size", 0)) > MAX_FILE:
                    result["warnings"].append(f"Skipped {item['name']} in Drive: it is over 20 MB.")
                    continue
                stem = re.sub(re.escape(suffix) + "$", "", item["name"], flags=re.I)
                file = target / safe(item["id"]) / ((re.sub(r"[^\w .()-]", "_", stem).strip(". ") or "file")[:100] + suffix)
                keep.add(file.relative_to(target).as_posix())
                changed = datetime.fromisoformat(item["modifiedTime"].replace("Z", "+00:00")).timestamp()
                if file.exists() and abs(file.stat().st_mtime - changed) < 1:
                    continue
                url = f"{DRIVE}/{item['id']}"
                reply = (self.get(f"{url}/export", mimeType=export) if export
                         else self.get(url, alt="media", supportsAllDrives="true"))
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(reply.content)
                os.utime(file, (changed, changed))
        if target.exists():
            prune(target, keep)
        return len(keep)


def safe(id: str) -> str:
    if not re.fullmatch(r"[\w-]+", id):
        raise ConnectionProblem(f"{id!r} isn't a valid Google id. For a folder, use the last part of its web address.")
    return id


def drive_format(item: dict) -> tuple[str | None, str | None]:
    kind = item["mimeType"]
    if kind == "application/vnd.google-apps.document":
        return "text/markdown", ".md"
    if kind == "application/vnd.google-apps.presentation":
        return "text/plain", ".txt"
    suffix = Path(item["name"]).suffix.lower()
    if kind == "application/pdf":
        suffix = ".pdf"
    return None, suffix if suffix in (".pdf", ".docx", ".md", ".txt") else None


def google_time(value: dict):
    if "date" in value:
        return date.fromisoformat(value["date"])
    return datetime.fromisoformat(value["dateTime"].replace("Z", "+00:00")).astimezone(timezone.utc)


def light_mail(raw: bytes) -> bytes:
    """The headers and text of a message, without attachments or tracking images."""
    mail, out = message_from_bytes(raw), EmailMessage()
    for name in KEEP_HEADERS:
        if mail.get(name):
            try:
                out[name] = re.sub(r"[\r\n]+\s*", " ", str(mail[name]))
            except (ValueError, IndexError):
                continue  # a malformed header is not worth losing the message for
    if mail.get("Authentication-Results"):  # the first one is Gmail's own; a sender could have added the rest
        out["Authentication-Results"] = re.sub(r"[\r\n]+\s*", " ", str(mail["Authentication-Results"]))
    out.set_content(mail_text(mail))
    return out.as_bytes()


def prune(folder: Path, keep: set[str]) -> None:
    """Remove copies of things that are gone from, or no longer chosen in, the source."""
    for file in list(folder.rglob("*")):
        if file.is_file() and file.relative_to(folder).as_posix() not in keep:
            file.unlink()
    for path in sorted((p for p in folder.rglob("*") if p.is_dir()), reverse=True):
        if not any(path.iterdir()):
            path.rmdir()


def pull_all(workspace: Path) -> tuple[dict, list[str]]:
    """Refresh every connection. A failure keeps the last copy and becomes a warning."""
    from .notion import Notion

    pulled, warnings = {}, []
    for name, chosen in settings(workspace).items():
        if name == "notes":  # nothing to copy: see notes.py
            continue
        source = {"slack": Slack, "google": Google, "notion": Notion}.get(name)
        if not source:
            warnings.append(f"connections.json has an unknown connection: {name}")
            continue
        try:
            result = source(workspace).pull(chosen)
        except ConnectionProblem as problem:
            warnings.append(f"{name.title()} was not refreshed, so its last copy was used. {problem}")
            continue
        warnings += result.pop("warnings")
        pulled[name] = result
    return pulled, warnings
