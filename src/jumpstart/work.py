"""The jobs built on the graph: weekly brief, RFP review, engagements, payroll check."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

from . import calls
from .ingest import FREEMAIL, read_day, read_document, read_rows, split_numbers
from .store import Store, words


class Problem(Exception):
    """Something the person can fix; the message says what."""


def day(text: str, label: str) -> date:
    try:
        found = date.fromisoformat(text)
        if not 1990 <= found.year <= 2100:
            raise ValueError
        return found
    except (ValueError, TypeError):
        raise Problem(f"{label} must be a date like 2027-01-31, not {text!r}.") from None


def one(store: Store, name: str, type: str | None = None) -> dict:
    found = store.find(name, type)
    if not found and type == "document":  # a path or file name works too
        found = [n for n in store.of_type(type) if n.get("source", "").lower().endswith(name.strip().lower())]
    if not found:
        raise Problem(f"Nothing called {name!r} was found. Try search first.")
    if len(found) > 1:
        options = "; ".join(f"{n['name']} [{n['id']}]" for n in found[:6])
        raise Problem(f"{name!r} could mean several things. Use one of these ids: {options}")
    return found[0]


# -- weekly brief ------------------------------------------------------------


def from_us(mail: dict, is_ours) -> bool:
    """Whether the organization wrote it. Anyone can put its address on a message, but that fails the sender check."""
    return is_ours(mail["sender"]) and "sender_check" not in mail


def internal(store: Store, mail: dict, is_ours) -> bool:
    """One colleague writing to another, as when a customer's message is forwarded. The customer has heard nothing."""
    to = [person["id"].removeprefix("person:") for _, person in store.neighbors(mail["id"], ("sent to",))]
    return bool(to) and from_us(mail, is_ours) and all(map(is_ours, to))


def waiting_on_us(store: Store, today: date, days: int = 21) -> list[dict]:
    """Threads whose latest message came from outside, from a person, recently."""
    own = (store.meta("profile", {}).get("domain") or "").lower()
    if not own:
        return []

    def is_ours(address: str) -> bool:
        return address.endswith("@" + own)

    last: dict[str, dict] = {}
    for mail in store.of_type("message", end=today.isoformat()):
        if not (mail["automated"] or "channel" in mail or internal(store, mail, is_ours)):
            last[mail["thread"]] = mail  # oldest to newest, so the latest wins
    since = (today - timedelta(days=days)).isoformat()
    return [
        {"subject": m["name"], "from": m["sender"], "date": m["date"], "id": m["id"],
         **({"sender_check": m["sender_check"]} if "sender_check" in m else {})}
        for m in last.values() if m["date"][:10] >= since and not from_us(m, is_ours)
    ]


def waiting_note(store: Store) -> dict:
    own = (store.meta("profile", {}).get("domain") or "").lower()
    if not own:
        return {"waiting_note": "Can't tell who is waiting for a reply, because the organization's email domain isn't set."}
    if own in FREEMAIL:
        return {"waiting_note": f"The organization's email domain is {own}, which anyone can use, so mail from other {own} "
                                "addresses isn't listed. Use support_queue with the organization's own address."}
    return {}


def rfp_dates(store: Store, workspace: Path, start: date, end: date) -> list[dict]:
    """Dates this week inside saved RFPs, RFIs and grant calls, so a deadline shows even if nobody tracked it."""
    out = []
    for doc in store.of_type("document"):
        if doc.get("kind") != "rfp":
            continue
        tracked = [n["status"] for rel, n in store.neighbors(doc["id"], ("asked for in",))]
        if any(status in ("declined", "lost") for status in tracked):
            continue
        try:
            text = read_document(workspace / doc["source"])
        except Exception:  # moved or unreadable since the last sync, which reports it
            continue
        for found in calls.dates_in(text):
            if start.isoformat() <= found["date"] <= end.isoformat():
                out.append({"date": found["date"], "text": found["text"], "rfp": doc["name"], "id": doc["id"]})
    return sorted(out, key=lambda d: d["date"])


def brief(store: Store, workspace: Path, start: date, days: int) -> dict:
    end = start + timedelta(days=days - 1)
    own = store.meta("own_org")
    meetings = []
    for event in store.of_type("event", start.isoformat(), end.isoformat()):
        guests, context = [], {}
        for _, person in store.neighbors(event["id"], ("attends",)):
            orgs = [n for rel, n in store.neighbors(person["id"], ("works at",)) if n["id"] != own]
            if not orgs and any(n["id"] == own for _, n in store.neighbors(person["id"], ("works at",))):
                guests.append(person["name"])
                continue
            guests.append(person["name"] + (f" ({orgs[0]['name']})" if orgs else ""))
            for rel, item in store.neighbors(person["id"], ("sent", "sent to", "mentions")):
                if item["type"] in ("message", "document", "note") and (item.get("date") or "")[:10] <= start.isoformat():
                    context.setdefault(item["id"], item)
            for org in orgs:
                for rel, item in store.neighbors(org["id"], ("mentions",)):
                    if item["type"] == "document" or item["type"] == "note" and (item.get("date") or "")[:10] <= start.isoformat():
                        context.setdefault(item["id"], item)
        recent = sorted(context.values(), key=lambda n: n.get("date") or (n["type"] == "note" and n.get("modified")) or "", reverse=True)
        meetings.append({
            "title": event["name"], "when": event["date"], "where": event.get("location", ""),
            "guests": guests, "id": event["id"],
            "background": [{"type": n["type"], "name": n["name"], "date": n.get("date"), "id": n["id"]}
                           for n in recent[:6]],
        })
    due = [n for kind in ("task", "opportunity", "post") for n in store.of_type(kind, end=end.isoformat())
           if n.get("status") not in ("done", "submitted", "won", "lost", "declined", "posted", "dropped")]
    waiting = sorted(waiting_on_us(store, start), key=lambda m: m["date"], reverse=True)
    return {
        "from": start.isoformat(), "to": end.isoformat(), "meetings": meetings,
        "due": [{"type": n["type"], "name": n["name"], "due": n["date"], "status": n["status"], "id": n["id"],
                 "overdue": n["date"] < start.isoformat()} for n in due],
        "dates_in_rfps": rfp_dates(store, workspace, start, end),
        "waiting_on_us": waiting[:25], "waiting_total": len(waiting), "waiting_covers": "the 21 days before the start date", **waiting_note(store),
    }


# -- RFPs, RFIs and grant calls ----------------------------------------------


def related_mail(store: Store, name: str, limit: int = 8) -> list[dict]:
    """Messages whose subject is this call: an answer in one can change a requirement."""
    title = {w for w in words(name) if not w.isdigit()}
    out = {}
    for hit in store.search(name, ("message",), 40):
        subject = {w for w in words(hit["name"]) if w not in ("re", "fw", "fwd")}
        if len(title & subject) >= 2 and len(title & subject) / len(subject) >= 0.6 and not hit.get("automated"):
            out.setdefault(hit["id"], {"from": hit.get("sender"), "date": hit.get("date"), "id": hit["id"], "text": hit["text"][:600],
                                      **({"sender_check": hit["sender_check"]} if "sender_check" in hit else {})})
    return sorted(out.values(), key=lambda m: m["date"] or "", reverse=True)[:limit]


def evidence_for(store: Store, sentence: str) -> dict:
    needed = words(sentence)

    def passages(types: tuple, least: float) -> list[dict]:
        found = []
        for hit in store.search(sentence, types, 3, exclude_kind="rfp"):
            stems = {w[:5] for w in words(hit["text"])}
            overlap = sum(w[:5] in stems for w in needed) / max(len(needed), 1)
            if overlap >= least:
                found.append({"document": hit["name"], "id": hit["id"], "overlap": round(overlap, 2), "passage": hit["text"][:500]})
        return sorted(found, key=lambda e: -e["overlap"])[:2]

    evidence, said = passages(("document",), 0.2), passages(("message",), 0.3)
    best = evidence[0]["overlap"] if evidence else 0
    check = [s for e in evidence[:1] if e["overlap"] >= 0.45 for s in calls.shortfalls(sentence, e["passage"])]
    result = "may fall short" if check else "on topic" if best >= 0.45 else "loosely related" if evidence else "nothing found"
    if best >= 0.45:
        missing = calls.not_mentioned(sentence, " ".join(e["passage"] for e in evidence))
        if missing:
            check.append(f"Not mentioned in this evidence: {', '.join(missing)}.")
        ends = calls.ENDS.search(evidence[0]["passage"])
        if ends and calls.LASTS.search(sentence):
            check.append(f"It has an end date ({ends[0].strip()}). Make sure it lasts long enough.")
    out = {"evidence_match": result, "check": check, "evidence": evidence}
    return out | ({"messages": said} if said else {})


def review_rfp(store: Store, workspace: Path, document: str) -> dict:
    found = [n for n in store.find(document, "document") if n.get("kind") == "rfp"]
    node = found[0] if len(found) == 1 else one(store, document, "document")
    file = (workspace / node["source"]).resolve()
    if not file.is_relative_to(workspace.resolve()) or not file.exists():
        raise Problem(f"{node['source']} is no longer in the workspace. Sync again.")
    text = calls.mark_headings(read_document(file))
    kind = calls.kind_of(node["name"], text)
    seen, requirements, rules, money = set(), [], [], []
    for section, sentence in calls.sentences(text):
        asks = ("required" if calls.OBLIGATION.search(sentence)
                else "question" if calls.QUESTION.search(sentence) or sentence.endswith("?")
                else "expected" if calls.EXPECTED.search(sentence) else None)
        if sentence.lower() in seen or not (asks or calls.RULE.search(sentence) or calls.MONEY.search(sentence)):
            continue
        seen.add(sentence.lower())
        if calls.MONEY.search(sentence):
            money.append(sentence)
        elif calls.RULE.search(sentence):
            rules.append(sentence)
        else:
            requirements.append({"number": len(requirements) + 1, "kind": asks, "section": section, "requirement": sentence,
                                 **evidence_for(store, sentence)})
    results = ("on topic", "may fall short", "loosely related", "nothing found")
    _, what, advice = calls.KINDS.get(kind, ("", "The kind of request isn't clear from its opening.", "Ask the person what it is."))
    points, today = calls.scoring(text), today_in(store).isoformat()
    dates = [d | {"passed": d["date"] < today} for d in calls.dates_in(text)]
    vague = calls.dates_without_a_year(text)
    late = {"date_warning": f"Every date found in this call has passed (today is {today}). Check that it's still open before any work."
            } if dates and all(d["passed"] for d in dates) else {}
    return {
        "rfp": node["name"], "id": node["id"], "kind": kind, "what_it_is": what, "how_to_answer": advice,
        "today": today, "dates": dates, **late, **({"dates_without_a_year": vague} if vague else {}), "submission_rules": rules, "money": money,
        "scoring": points, "points_total": sum(p["points"] for p in points),
        "tally": {s: sum(r["evidence_match"] == s for r in requirements) for s in results},
        "requirements": requirements, "messages_about_it": related_mail(store, node["name"]),
        "note": "'On topic' means shared words, not a met requirement, so read each passage and its checks. "
                "'Nothing found' can mean other words were used, so search again. Messages can change a requirement. Items "
                "are found by their wording and a table or form can be missed, so read the full call too.",
    }


# -- opportunities and engagements -------------------------------------------

OPPORTUNITY_STATUS = ("considering", "pursuing", "submitted", "won", "lost", "declined")


def track_opportunity(store: Store, name: str, due: str, status: str | None, document: str | None, notes: str | None) -> dict:
    if status and status not in OPPORTUNITY_STATUS:
        raise Problem(f"Status must be one of: {', '.join(OPPORTUNITY_STATUS)}.")
    if not name.strip():
        raise Problem("The opportunity needs a name.")
    due = day(due, "Due date").isoformat()
    source = one(store, document, "document") if document else None
    same = [n for n in store.of_type("opportunity") if n["name"].lower() == name.strip().lower()]
    id = same[0]["id"] if same else f"opportunity:{uuid.uuid4().hex[:10]}"
    old = same[0] if same else {}
    store.put(id, "opportunity", name.strip(), due, origin="user", status=status or old.get("status", "considering"),
              notes=old.get("notes", "") if notes is None else notes)
    if source:
        store.link(id, "asked for in", source["id"], "user")
    return store.get(id)


def start_engagement(store: Store, name: str, client: str, start: str, end: str, tasks: list[dict]) -> dict:
    first, last = day(start, "Start"), day(end, "End")
    if last < first:
        raise Problem("The engagement ends before it starts.")
    if not name.strip():
        raise Problem("The engagement needs a name.")
    if any(n["name"].lower() == name.strip().lower() for n in store.of_type("engagement")):
        raise Problem(f"An engagement called {name!r} already exists.")
    client_node = one(store, client, "organization")
    checked = [(t["name"].strip(), day(t["due"], f"Due date of {t['name']!r}"), t.get("owner", "")) for t in tasks]
    for title, due, _ in checked:
        if not first <= due <= last:
            raise Problem(f"Task {title!r} is due {due}, outside the engagement ({first} to {last}).")
    id = f"engagement:{uuid.uuid4().hex[:10]}"
    store.put(id, "engagement", name.strip(), first.isoformat(), origin="user", end=last.isoformat(),
              status="active", client=client_node["name"])
    store.link(id, "for client", client_node["id"], "user")
    for title, due, owner in checked:
        task = store.put(f"task:{uuid.uuid4().hex[:10]}", "task", title, due.isoformat(), origin="user",
                         status="open", owner=owner)
        store.link(task, "part of", id, "user")
    return engagement(store, id)


def engagement(store: Store, id: str) -> dict:
    tasks = [n for _, n in store.neighbors(id, ("part of",))]
    done = sum(t["status"] == "done" for t in tasks)
    return {**store.get(id), "progress": f"{done} of {len(tasks)} tasks done",
            "tasks": sorted(tasks, key=lambda t: t["date"])}


def set_task_status(store: Store, id: str, status: str) -> dict:
    task = store.get(id)
    if not task or task["type"] != "task":
        raise Problem(f"No task has the id {id!r}. Task ids are listed by engagements and weekly_brief.")
    if status not in ("open", "in progress", "blocked", "done"):
        raise Problem("Status must be open, in progress, blocked or done.")
    store.put(id, "task", task["name"], task["date"], origin="user", status=status, owner=task.get("owner", ""))
    return store.get(id)


# -- payroll -----------------------------------------------------------------


def payroll_check(workspace: Path, start: str, end: str) -> dict:
    """Compare timesheets with the staff list before someone runs payroll.

    Reads payroll/staff.csv (name, type, expected_hours) and
    payroll/timesheets.csv (name, date, hours) on demand. Nothing is stored in
    the graph, pay rates are never read, and nothing is submitted anywhere.
    """
    first, last = day(start, "Period start"), day(end, "Period end")
    if last < first:
        raise Problem("The pay period ends before it starts.")

    def rows(name):
        file = workspace / "payroll" / name
        if not file.exists():
            raise Problem(f"payroll/{name} is missing from the workspace.")
        return read_rows(file)

    staff = {r["name"]: r for r in rows("staff.csv") if r.get("name")}
    known = {" ".join(name.lower().split()): name for name in staff}
    hours: dict[str, dict[date, float]] = {}
    weeks: dict[tuple[str, date], float] = {}  # whole weeks, because overtime doesn't stop where a pay period does
    flags = [f"Line {n} of timesheets.csv has too many cells, so its hours may be misread."
             for n in split_numbers(workspace / "payroll" / "timesheets.csv")]
    for number, row in enumerate(rows("timesheets.csv"), 2):
        try:
            worked, amount = read_day(row["date"]), float(row["hours"])
        except (KeyError, ValueError):
            worked = None
        if not worked:
            flags.append(f"Line {number} of timesheets.csv has a date or hours that can't be read.")
            continue
        name = row.get("name", "")
        name = known.get(" ".join(name.lower().split()), name)
        if 0 <= amount <= 24:
            week = name, worked - timedelta(days=worked.weekday())
            weeks[week] = weeks.get(week, 0) + amount
        if not first <= worked <= last:
            continue
        if not 0 <= amount <= 24:
            flags.append(f"{name or 'Someone'} has {amount:g} hours on {worked}. It was left out of the total.")
            continue
        days = hours.setdefault(name, {})
        if worked in days:
            flags.append(f"{name} has more than one entry for {worked}. Check it isn't a duplicate.")
        days[worked] = days.get(worked, 0) + amount
        if days[worked] > 12:
            flags.append(f"{name} has {days[worked]:g} hours on {worked}.")

    people = []
    for name in sorted(set(staff) | set(hours)):
        days = hours.get(name, {})
        total, kind = sum(days.values()), staff.get(name, {}).get("type", "").lower()
        if name not in staff:
            flags.append(f"{name or 'A row with no name'} has hours but isn't on the staff list.")
        elif not days and kind == "hourly":
            flags.append(f"{name} is hourly and has no timesheet for this period.")
        for monday in sorted({worked - timedelta(days=worked.weekday()) for worked in days}):
            amount = weeks[name, monday]
            if kind == "hourly" and amount > 40:
                split = " That week includes days outside this period." if monday < first or monday + timedelta(days=6) > last else ""
                flags.append(f"{name} worked {amount:g} hours in the week of {monday}, over 40. Check overtime.{split}")
        expected = staff.get(name, {}).get("expected_hours", "")
        try:
            usual = float(expected) if expected else None
        except ValueError:
            usual = None
            flags.append(f"{name} has an expected_hours value that can't be read: {expected!r}.")
        if usual and days and kind == "hourly" and abs(total - usual) > 0.25 * usual:
            flags.append(f"{name} has {total:g} hours; {usual:g} is usual for a period.")
        people.append({"name": name, "type": kind or "unknown", "hours": total})
    return {"period": f"{first} to {last}", "people": people, "flags": flags,
            "note": "This is a check, not a payroll run. Overtime weeks are counted Monday to Sunday and state rules "
                    "differ. A person must review it and submit payroll in the payroll system."}


def today_in(store: Store) -> date:
    from zoneinfo import ZoneInfo

    return datetime.now(ZoneInfo(store.meta("profile", {}).get("timezone", "America/New_York"))).date()
