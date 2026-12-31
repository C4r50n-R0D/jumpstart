"""Read a workspace folder of ordinary exports into the graph.

  profile.json     who the organization is
  contacts.csv     name, email, organization, role
  inbox/           mail: .mbox exports or single .eml messages
  slack/           an unzipped Slack export, or what the Slack connection copied
  calendar/*.ics   calendar export
  documents/       .md .txt .docx .pdf
  rfps/            RFPs, RFIs, bids and grant calls, same formats
  notes/           the person's notes, see notes.py
  payroll/         see payroll.py (never copied into the graph)
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import mailbox
import re
import zipfile
from datetime import date, datetime, timedelta
from email import message_from_bytes
from email.header import decode_header, make_header
from email.utils import getaddresses, parsedate_to_datetime
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

import icalendar
import recurring_ical_events

from .store import Store

FREEMAIL = {
    "gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "yahoo.com",
    "icloud.com", "me.com", "aol.com", "proton.me", "protonmail.com", "msn.com", "comcast.net",
}
TEXT_TYPES = {".md", ".txt", ".docx", ".pdf"}
AUTOMATED = re.compile(r"no-?reply|do-?not-?reply|mailer-daemon|notifications?@", re.I)


class ImportProblem(Exception):
    """The workspace can't be imported; the message says how to fix it."""


FAILED = re.compile(r"\bdmarc=fail|^(?!.*\bdkim=pass).*\bspf=(?:hard)?fail", re.I | re.S)


def slug(text: str) -> str:
    """A name as an id. Names written in another alphabet keep their own letters, or they would all share one id."""
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or re.sub(r"[\W_]+", "-", text.lower()).strip("-")


def load_profile(workspace: Path) -> dict:
    file = workspace / "profile.json"
    if not file.exists():
        raise ImportProblem(f"No profile.json in {workspace}. Set up the organization first.")
    try:
        profile = json.loads(file.read_text("utf-8"))
    except ValueError as error:
        raise ImportProblem(f"profile.json can't be used: {error}") from error
    if not isinstance(profile, dict) or any(not isinstance(profile.get(k, ""), str) for k in ("name", "domain", "timezone", "mission")):
        raise ImportProblem("profile.json is damaged: name, domain, timezone and mission must all be text. Set up the organization again.")
    try:
        ZoneInfo(profile.get("timezone", "America/New_York"))
    except (ValueError, KeyError, OSError) as error:
        raise ImportProblem(f"The time zone {profile['timezone']!r} isn't known. Use a name such as America/Chicago.") from error
    if not profile.get("name"):
        raise ImportProblem("profile.json needs a 'name' for the organization.")
    return profile


class Importer:
    def __init__(self, store: Store, workspace: Path, today: date | None = None):
        self.store = store
        self.root = workspace.resolve()
        self.profile = load_profile(self.root)
        self.zone = ZoneInfo(self.profile.get("timezone", "America/New_York"))
        self.today = today or datetime.now(self.zone).date()
        self.own_domain = self.profile.get("domain", "").lower()
        self.own_org = "org:" + slug(self.profile["name"])
        self.orgs: dict[str, str] = {}  # email domain -> org node id
        self.people: dict[str, str] = {}  # email -> best known name
        self.named: dict[str, str] = {}  # lowercase name -> node id, for mentions
        self.read: dict[str, tuple] = {}  # message id -> what it said, to tell a second copy from a different message
        self.reused = self.future = 0
        self.warnings: list[str] = []

    def run(self) -> dict:
        self.store.clear("import")
        self.store.set_meta("own_org", self.own_org)
        self.store.set_meta("profile", self.profile)
        self._org(self.profile["name"], self.own_domain)
        self.store.add_text(self.own_org, f"{self.profile['name']}. {self.profile.get('mission', '')}")
        texts: list[tuple[str, str]] = []
        try:
            self._contacts()
        except (OSError, csv.Error) as error:  # one bad list must not lose everything else
            self.warnings.append(f"Skipped contacts.csv: {error}")
        for step in (self._mail, self._slack, self._calendar, self._documents):
            texts += step()
        link_mentions(self.store, self.named, texts)
        if self.reused:
            self.warnings.append(f"{self.reused} emails carry the same message ID as another email but say something different, "
                                 "so both were kept. Check who sent each one.")
        if self.future:
            self.warnings.append(f"{self.future} emails are dated in the future. The sender's clock may be wrong.")
        self.store.set_meta("last_sync", datetime.now(self.zone).isoformat(timespec="seconds"))
        return {"loaded": self.store.counts(), "warnings": self.warnings}

    # -- shared pieces -----------------------------------------------------

    def _files(self, folder: str, suffixes: set[str]) -> list[Path]:
        base = self.root / folder
        found = []
        for file in sorted(base.rglob("*")) if base.is_dir() else []:
            if not file.is_file() or file.name.startswith((".", "~$")):
                continue
            if not file.resolve().is_relative_to(self.root):
                self.warnings.append(f"Skipped {file.name}: it links to a file outside the workspace.")
            elif file.suffix.lower() not in suffixes:
                self.warnings.append(f"Skipped {folder}/{file.name}: {file.suffix or 'no'} files aren't supported yet.")
            else:
                found.append(file)
        return found

    def _rel(self, file: Path) -> str:
        return file.relative_to(self.root).as_posix()

    def _org(self, name: str, domain: str = "") -> str:
        id = "org:" + slug(name)
        self.store.put(id, "organization", name, ours=id == self.own_org)
        self.named[name.lower()] = id
        if domain and domain not in FREEMAIL:
            self.orgs[domain] = id
        return id

    def _person(self, email: str, name: str = "", **props) -> str:
        email = email.lower().strip()
        id, domain = f"person:{email}", email.rpartition("@")[2]
        if email not in self.people:
            known = name.strip() or email.partition("@")[0].replace(".", " ").title()
            self.people[email] = known
            self.store.put(id, "person", known, email=email, **props)
            self.named.setdefault(known.lower(), id)
            if domain and domain not in FREEMAIL:
                org = self.orgs.get(domain)
                if not org:
                    guess = domain.split(".")[0].replace("-", " ").title()
                    # A lookalike domain must not join the organization whose name it copies.
                    org = self._org(domain if self.store.get("org:" + slug(guess)) else guess, domain)
                self.store.link(id, "works at", org)
        return id

    # -- sources -----------------------------------------------------------

    def _contacts(self) -> None:
        file = self.root / "contacts.csv"
        if not file.exists():
            return
        rows = [contact(row) for row in read_rows(file)]
        for row in rows:  # organizations first, so every domain is known by its real name
            if row.get("organization"):
                self._org(row["organization"], row.get("email", "").lower().rpartition("@")[2])
        for row in rows:
            if "@" not in row.get("email", ""):
                if row.get("name"):
                    self.warnings.append(f"Contact {row['name']} has no email address, so it was skipped.")
                continue
            id = self._person(row["email"], row.get("name", ""), role=row.get("role", ""))
            if row.get("organization"):
                self.store.link(id, "works at", "org:" + slug(row["organization"]))

    def _mail(self) -> list[tuple[str, str]]:
        texts, roots = [], {}
        for file in self._files("inbox", {".mbox", ".eml"}):
            single = file.suffix.lower() == ".eml"
            for number, mail in enumerate([message_from_bytes(file.read_bytes())] if single
                                          else mailbox.mbox(file, create=False)):
                try:
                    texts.append(self._message(mail, file, roots))
                except Exception as error:  # one bad message must not lose the rest
                    self.warnings.append(f"Skipped message {number + 1} in {file.name}: {error}")
        return texts

    def _message(self, mail, file: Path, roots: dict[str, str]) -> tuple[str, str]:
        def header(name):
            return str(make_header(decode_header(mail.get(name, "") or ""))).replace("\n", " ").strip()

        subject, body = header("Subject") or "(no subject)", mail_text(mail)
        senders = [(n, a) for n, a in getaddresses([header("From")]) if "@" in a]
        if not senders:
            raise ValueError("no sender")
        try:
            sent = parsedate_to_datetime(mail["Date"])
        except (TypeError, ValueError):
            raise ValueError("no date that can be read") from None
        if sent.tzinfo is None:
            sent = sent.replace(tzinfo=self.zone)
        message_id = (mail.get("Message-ID") or "").strip()
        key = message_id or f"{mail['Date']}{senders}{subject}"
        said = (senders[0][1].lower(), sent, subject, " ".join(body.split()))
        id = "message:" + hashlib.sha256(key.encode()).hexdigest()[:16]
        if self.read.setdefault(id, said) != said:  # anyone can copy an ID, so it can't replace the first message
            id = "message:" + hashlib.sha256(f"{key}{said}".encode()).hexdigest()[:16]
            self.reused += id not in self.read
            self.read[id] = said
        if self.store.get(id):  # the same message in two exports
            return id, ""
        self.future += sent > datetime.now(self.zone) + timedelta(days=1)

        # A reply names its ancestors; the first known one gives the thread.
        ancestors = re.findall(r"<[^>]+>", f"{mail.get('References', '')} {mail.get('In-Reply-To', '')}")
        thread = next((roots[a] for a in ancestors if a in roots), ancestors[0] if ancestors else key)
        for part in [*ancestors, message_id]:
            if part:
                roots.setdefault(part, thread)

        name, address = senders[0]
        self.store.put(
            id, "message", subject, sent.astimezone(self.zone).isoformat(timespec="minutes"), self._rel(file),
            sender=address.lower(), thread=hashlib.sha256(thread.encode()).hexdigest()[:12],
            automated=bool(AUTOMATED.search(address) or mail.get("List-Unsubscribe") or mail.get("List-Id") or auto_reply(mail)),
            # Only the first of these headers was added by the organization's own mail service.
            **({"sender_check": "failed: this may not be from the address it shows"}
               if FAILED.search(str(mail.get("Authentication-Results", ""))) else {}),
        )
        self.store.link(self._person(address, name), "sent", id)
        for name, address in getaddresses([header("To"), header("Cc")]):
            if "@" in address:
                self.store.link(id, "sent to", self._person(address, name))
        for part in split_text(body):
            self.store.add_text(id, f"{subject}\n{part}")
        return id, f"{subject}\n{body}"

    def _slack(self) -> list[tuple[str, str]]:
        base, texts = self.root / "slack", []
        if not (base / "users.json").exists():
            return texts
        users = {}
        try:
            listed = [u for u in json.loads((base / "users.json").read_text("utf-8")) if u["id"]]
        except (ValueError, TypeError, KeyError) as error:
            self.warnings.append(f"Skipped all Slack messages, because slack/users.json can't be read: {error}")
            return texts
        odd = 0
        for user in listed:
            profile = user.get("profile", {})
            name = profile.get("real_name") or user.get("real_name") or user.get("name") or user["id"]
            users[user["id"]] = (name, (profile.get("email") or "").lower())
        for file in sorted(base.glob("*/*.json")):
            channel = file.parent.name
            channel_id = self.store.put(f"channel:{slug(channel)}", "channel", f"#{channel}", source=f"slack/{channel}")
            try:
                posts = json.loads(file.read_text("utf-8"))
            except ValueError as error:
                self.warnings.append(f"Skipped {self._rel(file)}: {error}")
                continue
            for post in posts:
                if not isinstance(post, dict) or not re.fullmatch(r"\d+(\.\d+)?", str(post.get("ts"))):
                    odd += 1
                    continue
                if post.get("subtype") not in (None, "thread_broadcast", "file_share", "me_message"):
                    continue  # joins, renames and bots
                if not post.get("user") or not (post.get("text") or "").strip():
                    continue
                text = re.sub(r"<@(\w+)>", lambda m: "@" + users.get(m[1], (m[1], ""))[0], post["text"])
                text = unescape(re.sub(r"<([^|>]+)\|([^>]+)>", r"\2", text))
                name, email = users.get(post["user"], (post["user"], ""))
                sent = datetime.fromtimestamp(float(post["ts"]), self.zone).isoformat(timespec="minutes")
                first = " ".join(text.split())
                id = self.store.put(
                    f"message:slack-{slug(channel)}-{post['ts']}", "message",
                    f"#{channel}: {first[:70]}{'...' if len(first) > 70 else ''}", sent, self._rel(file),
                    sender=email or name, channel=channel, automated=False,
                    thread=f"slack-{slug(channel)}-{post.get('thread_ts') or post['ts']}")
                person = self._person(email, name) if email else self.store.put(
                    f"person:slack-{post['user'].lower()}", "person", name)
                self.store.link(person, "sent", id)
                self.store.link(id, "posted in", channel_id)
                for part in split_text(text):
                    self.store.add_text(id, f"#{channel} {name}\n{part}")
                texts.append((id, text))
        if odd:
            self.warnings.append(f"Skipped {odd} posts in the Slack files that can't be read.")
        return texts

    def _calendar(self) -> list[tuple[str, str]]:
        texts = []
        window = self.today - timedelta(days=180), self.today + timedelta(days=365)
        for file in self._files("calendar", {".ics"}):
            try:
                calendar = icalendar.Calendar.from_ical(file.read_bytes())
                whole = [c for c in calendar.subcomponents if c.name != "VEVENT" or "DTSTART" in c]
                if len(whole) < len(calendar.subcomponents):
                    self.warnings.append(f"Skipped {len(calendar.subcomponents) - len(whole)} events without a start time in {file.name}.")
                    calendar.subcomponents = whole
                events = recurring_ical_events.of(calendar).between(*window)
            except Exception as error:
                self.warnings.append(f"Skipped {file.name}: {error}")
                continue
            for event in events:
                if str(event.get("STATUS", "")).upper() == "CANCELLED":
                    continue
                start = event["DTSTART"].dt
                if isinstance(start, datetime):
                    start = (start if start.tzinfo else start.replace(tzinfo=self.zone)).astimezone(self.zone)
                    when = start.isoformat(timespec="minutes")
                else:
                    when = start.isoformat()
                title, notes = str(event.get("SUMMARY", "(untitled)")), str(event.get("DESCRIPTION", ""))
                uid = hashlib.sha256(f"{event.get('UID')}{when}".encode()).hexdigest()[:16]
                id = self.store.put(f"event:{uid}", "event", title, when, self._rel(file),
                                    location=str(event.get("LOCATION", "")), notes=notes[:1000])
                guests = event.get("ATTENDEE", [])
                for guest in guests if isinstance(guests, list) else [guests]:
                    address = re.sub(r"^mailto:", "", str(guest), flags=re.I)
                    if "@" in address:
                        self.store.link(self._person(address, str(guest.params.get("CN", ""))), "attends", id)
                self.store.add_text(id, f"{title}\n{notes}\n{event.get('LOCATION', '')}")
                texts.append((id, f"{title}\n{notes}"))
        return texts

    def _documents(self) -> list[tuple[str, str]]:
        texts = []
        for folder, kind in (("documents", "document"), ("rfps", "rfp")):
            for file in self._files(folder, TEXT_TYPES):
                try:
                    text = read_document(file)
                except Exception as error:
                    self.warnings.append(f"Skipped {file.name}: {error}")
                    continue
                if not text.strip():
                    self.warnings.append(f"{file.name} has no readable text. If it is a scan, run text recognition first.")
                    continue
                heading = re.search(r"^#\s+(.+)", text, re.M)
                name = heading.group(1).strip() if heading else file.stem.replace("-", " ").replace("_", " ")
                changed = datetime.fromtimestamp(file.stat().st_mtime, self.zone).date().isoformat()
                id = self.store.put(f"doc:{self._rel(file)}", "document", name, None, self._rel(file),
                                    kind=kind, modified=changed)
                for part in split_text(text):
                    self.store.add_text(id, f"{name}\n{part}")
                texts.append((id, text))
        return texts


def link_mentions(store: Store, named: dict[str, str], texts: list[tuple[str, str]], origin: str = "import") -> None:
    # Single short words make false links, so only distinctive names count.
    own = store.meta("own_org")
    starts: dict[str, list[str]] = {}  # first word -> names, longest first. One big pattern is slow with many contacts.
    for name, id in named.items():
        first = re.match(r"\w+", name)
        if id != own and first and (" " in name or len(name) >= 6):
            starts.setdefault(first[0], []).append(name)
    for names in starts.values():
        names.sort(key=len, reverse=True)
    for id, text in texts:
        text, done = " ".join(text.lower().split()), 0
        for word in re.finditer(r"\w+", text):
            if word.start() < done:
                continue
            for name in starts.get(word[0], ()):
                end = word.start() + len(name)
                if text.startswith(name, word.start()) and not re.match(r"\w\w", text[end - 1:end + 1]):
                    store.link(id, "mentions", named[name], origin)
                    done = end
                    break


# -- file reading ----------------------------------------------------------


def csv_text(file: Path) -> str:
    """A spreadsheet export as text. Excel saves plain CSV in the Windows alphabet, not UTF-8."""
    raw = file.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", "replace")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", "replace")


def read_rows(file: Path) -> list[dict[str, str]]:
    """The rows of a CSV, with lowercase column names. Blank rows are left out."""
    rows = [{(k or "").strip().lower(): (v or "").strip() for k, v in row.items() if not isinstance(v, list)}
            for row in csv.DictReader(io.StringIO(csv_text(file), newline=""))]
    return [row for row in rows if any(row.values())]


def split_numbers(file: Path) -> list[int]:
    """Lines with more cells than the heading, as when 1,200 is typed without quotation marks and becomes 1 and 200."""
    rows = csv.reader(io.StringIO(csv_text(file), newline=""))
    width = len(next(rows, []))
    return [number for number, row in enumerate(rows, 2) if any(cell.strip() for cell in row[width:])]


DAYS = ("%m/%d/%Y", "%m/%d/%y", "%m/%d/%Y %H:%M", "%m/%d/%Y %I:%M %p", "%Y-%m-%d %H:%M", "%b %d, %Y", "%B %d, %Y")


def read_day(text: str) -> date | None:
    """A date as spreadsheets and exports write it. Slashes are read the US way, month first."""
    text = text.strip()
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        pass
    for pattern in DAYS:
        try:
            return datetime.strptime(text, pattern).date()
        except ValueError:
            continue
    return None


# Column names in contact lists exported from Google and Outlook.
CONTACT = {
    "name": ("name", "full name", "display name"),
    "email": ("email", "email address", "e-mail address", "e-mail 1 - value"),
    "organization": ("organization", "company", "organization name", "organization 1 - name"),
    "role": ("role", "job title", "title", "organization title", "organization 1 - title"),
}


def contact(row: dict[str, str]) -> dict[str, str]:
    out = {ours: next((row[c] for c in names if row.get(c)), "") for ours, names in CONTACT.items()}
    out["name"] = out["name"] or f"{row.get('first name', '')} {row.get('last name', '')}".strip()
    return out


def auto_reply(mail) -> bool:
    """An out-of-office note or a "we got your message", which answers nobody."""
    return bool((mail.get("Auto-Submitted") or "no").strip().lower() != "no" or mail.get("X-Autoreply")
                or re.search("auto.?reply", mail.get("Precedence") or "", re.I))


class Visible(HTMLParser):
    """The HTML a reader would see. Comments and hidden parts can carry text aimed only at an assistant."""

    EMPTY = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}

    def __init__(self, html: str):
        super().__init__(convert_charrefs=True)
        self.open: list[tuple[str, bool]] = []
        self.out: list[str] = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        given = {name: value or "" for name, value in attrs}
        if tag in ("br", "p", "div", "tr", "li"):
            self.out.append("\n")
        if tag not in self.EMPTY:
            hidden = tag in ("script", "style", "title") or "hidden" in given or bool(
                re.search(r"display\s*:\s*none|visibility\s*:\s*hidden", given.get("style", ""), re.I))
            self.open.append((tag, hidden))

    def handle_endtag(self, tag):
        if tag in ("p", "div", "tr", "li"):
            self.out.append("\n")
        elif tag in ("td", "th"):
            self.out.append(" ")
        if tag in [name for name, _ in self.open]:
            while self.open.pop()[0] != tag:
                pass

    def handle_data(self, data):
        if not any(hidden for _, hidden in self.open):
            self.out.append(data)


def mail_text(mail) -> str:
    plain, html = [], []
    for part in mail.walk():
        if part.get_content_disposition() == "attachment" or part.is_multipart():
            continue
        if part.get_content_type() in ("text/plain", "text/html"):
            raw = part.get_payload(decode=True) or b""
            try:
                text = raw.decode(part.get_content_charset() or "utf-8", "replace")
            except LookupError:
                text = raw.decode("utf-8", "replace")
            (plain if part.get_content_type() == "text/plain" else html).append(text)
    if plain:
        # Drop quoted history: each earlier message is imported on its own.
        # An .mbox file writes a line that starts with "From " as ">From ", and that line isn't a quote.
        lines = (line[1:] if line.startswith(">From ") else line for line in "\n".join(plain).splitlines())
        return "\n".join(line for line in lines if not line.startswith(">")).strip()
    return re.sub(r"\n\s*\n\s*", "\n\n", "".join(Visible("\n".join(html)).out)).strip()


def read_document(file: Path) -> str:
    kind = file.suffix.lower()
    if kind == ".pdf":
        from pypdf import PdfReader

        return "\n\n".join(page.extract_text() or "" for page in PdfReader(file).pages)
    if kind == ".docx":
        w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        with zipfile.ZipFile(file) as archive:
            tree = ElementTree.fromstring(archive.read("word/document.xml"))
        return "\n\n".join("".join(t.text or "" for t in p.iter(f"{w}t")) for p in tree.iter(f"{w}p"))
    return file.read_text("utf-8-sig", errors="replace")


def split_text(text: str, size: int = 900) -> list[str]:
    """Passages of up to about `size` characters, each under its own heading."""
    parts, heading, current = [], "", ""
    for block in re.split(r"\n\s*\n", text):
        block = block.strip()
        if not block:
            continue
        title = re.match(r"#+\s+(.+)", block)
        if title or len(current) + len(block) > size:
            if current:
                parts.append(f"{heading}\n{current}".strip())
            current = ""
        if title:
            heading, block = title.group(1), block[title.end():].strip()
        while len(block) > size:
            cut = block.rfind(" ", 0, size)
            cut = cut if cut > 0 else size
            parts.append(f"{heading}\n{block[:cut]}".strip())
            block = block[cut:].strip()
        current = f"{current}\n\n{block}".strip()
    if current:
        parts.append(f"{heading}\n{current}".strip())
    return parts
