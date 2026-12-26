"""Support email: which conversations need an answer, in what order, and what was decided about each."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from .ingest import FREEMAIL
from .store import Store
from .work import Problem, from_us, internal

STATUS = ("open", "drafted", "waiting on customer", "escalated", "closed")
PRIORITY = ("urgent", "high", "normal", "low")
# Wording that suggests a priority. The assistant reads each message and has the last word.
SIGNALS = [
    ("safety", "urgent", r"\b(injur\w*|unsafe|al+erg\w*|poison\w*|ambulance|emergenc\w*|threat(s|en\w*)?|suicid\w*|abus(e|ed|ive))\b|"
                         r"\b(got|made \w+|getting|felt) (sick|ill|hurt)\b|"
                         r"\b(hospital\w*|chok(ed|ing)|overdos\w*|bleeding|hives|vomit\w*|throwing up|threw up|mou?ldy?|enferm[oa]s?)\b|"
                         r"\b(stopped|trouble|difficulty|can.?t|not) breath\w*|\b(smell\w*( of)? gas|gas leak|(glass|metal) in)\b|"
                         r"\b(kill(ing)?|hurt(ing)?|harm(ing)?) (myself|himself|herself|themsel\w+)\b|\bend (my|it) (life|all)\b"),
    ("security", "urgent", r"\b(someone|somebody|another (person|customer|client|family)).?s? (else.s )?(records?|information|data|account|file)\b|"
                           r"\b(hacked|data breach|phish\w*|fraud\w*|identity theft|unauthori[sz]ed)\b"),
    ("legal", "urgent", r"\b(lawyers?|attorneys?|lawsuits?|legal action|subpoena\w*|discriminat\w*|suing|sue you)\b"),
    ("not working", "high", r"\b(outage|(is|are|been|went) down|(not|isn.t|stopped|doesn.t|won.t) (working|work|load)|"
                            r"(can.?t|cannot|unable to) (log ?in|sign ?in|access))\b"),
    ("money", "high", r"\b(refunds?|chargebacks?|overcharged|(charged|billed) (me )?(twice|again|two times)|double.charged)\b"),
    ("time limit", "high", r"\b(asap|(?<!not )(?<!isn't )urgent(ly|e)?|immediately|right away|(by|before) (today|tonight|tomorrow|noon)|need\w* .{0,40}\btoday)\b"),
    ("unhappy", "high", r"\b(unacceptable|disappointed|frustrat\w*|complain(t|ts|ing)|still waiting|no one (has|is)|nobody (has|is)|"
                        r"(second|third|fourth) time|never heard)\b"),
]


def moment(text: str | None, zone: ZoneInfo) -> datetime:
    if not text:
        return datetime.now(zone)
    try:
        when = datetime.fromisoformat(text)
        if not 1990 <= when.year <= 2100:
            raise ValueError
    except (ValueError, TypeError):
        raise Problem(f"as_of must be a date or time like 2027-01-31 or 2027-01-31T09:00, not {text!r}.") from None
    if len(text) == 10:  # a date alone means the end of that day
        when += timedelta(days=1, minutes=-1)
    return when.astimezone(zone) if when.tzinfo else when.replace(tzinfo=zone)


def ours(store: Store, mailbox: str):
    """Whether an address belongs to the organization. A shared mail provider's domain proves nothing."""
    own = (store.meta("profile", {}).get("domain") or "").lower()
    own = "" if own in FREEMAIL else own
    if not own and not mailbox:
        raise Problem("Say which address support mail goes to (mailbox), because the organization has no email domain of its own set.")
    return lambda address: address == mailbox or bool(own) and address.endswith("@" + own)


def signals(text: str) -> list[dict]:
    out = []
    for name, priority, pattern in SIGNALS:
        found = re.search(pattern, text.replace("’", "'"), re.I)
        if found:
            out.append({"signal": name, "suggests": priority, "words": found[0]})
    return out


def threads(store: Store, now: datetime) -> dict[str, list[dict]]:
    """Mail up to now, by conversation. A date in the real future is the sender's mistake, so that mail is kept."""
    out: dict[str, list[dict]] = {}
    wrong = datetime.now(now.tzinfo) + timedelta(days=1)
    for mail in store.of_type("message"):
        if "channel" not in mail and not now < datetime.fromisoformat(mail["date"]) <= wrong:
            out.setdefault(mail["thread"], []).append(mail)
    return out


def queue(store: Store, mailbox: str, as_of: str | None, days: int, hours: dict[str, int], limit: int) -> dict:
    mailbox = mailbox.strip().lower()
    zone = ZoneInfo(store.meta("profile", {}).get("timezone", "America/New_York"))
    now, is_ours = moment(as_of, zone), ours(store, mailbox)
    since = now - timedelta(days=days)
    tickets = {t["id"].removeprefix("ticket:"): t for t in store.of_type("ticket")}
    waiting, automated, set_aside, older, topics, seen = [], [], 0, 0, {}, {}

    def to_mailbox(mail: dict) -> bool:
        return not mailbox or mail["sender"] == mailbox or any(
            person["id"] == f"person:{mailbox}" for _, person in store.neighbors(mail["id"], ("sent to",)))

    every, matched = threads(store, now), False
    for mails in every.values():
        for sender in {m["sender"] for m in mails}:
            seen[sender] = seen.get(sender, 0) + 1
    for thread, mails in every.items():
        mails = sorted(mails, key=lambda m: datetime.fromisoformat(m["date"]))
        ticket = tickets.get(thread, {})
        kept = ticket.get("status") in ("open", "drafted", "escalated")
        if not any(map(to_mailbox, mails)):
            continue
        matched = True
        if datetime.fromisoformat(mails[-1]["date"]) < since and not kept:
            people = [m for m in mails if not m["automated"] and not internal(store, m, is_ours)]
            older += bool(people) and not from_us(people[-1], is_ours) and ticket.get("status") not in ("closed", "waiting on customer")
            continue
        if ticket.get("topic"):
            topics[ticket["topic"]] = topics.get(ticket["topic"], 0) + 1
        people = [m for m in mails if not m["automated"] and not internal(store, m, is_ours)]
        if not people:
            if mails[-1]["automated"] and not is_ours(mails[-1]["sender"]):
                automated.append({"subject": mails[-1]["name"], "from": mails[-1]["sender"], "date": mails[-1]["date"], "id": mails[-1]["id"]})
            continue
        unanswered = []
        for mail in reversed(people):
            if from_us(mail, is_ours):
                break
            unanswered.insert(0, mail)
        # Ids, not times: two messages can share a minute, and a sender's clock can be wrong.
        newer = [m for m in unanswered if (m["id"] not in ticket["seen"] if "seen" in ticket else m["date"] > ticket.get("as_of", ""))]
        settled = ticket.get("status") in ("closed", "waiting on customer") and not newer
        if settled or (not unanswered and ticket.get("status") != "escalated"):
            set_aside += 1
            continue
        about = unanswered or people[-1:]
        text = "\n".join(store.text(m["id"]) for m in about)
        hints = signals(f"{about[0]['name']}\n{text}")
        priority = next((p for p in PRIORITY if any(h["suggests"] == p for h in hints)), "normal")
        if len(unanswered) > 2 and priority == "normal":
            priority = "high"
        if ticket.get("priority") and not (newer and PRIORITY.index(priority) < PRIORITY.index(ticket["priority"])):
            priority = ticket["priority"]  # a person's decision stands unless a newer message is more serious
        first = datetime.fromisoformat(about[0]["date"])
        customer = next((m["sender"] for m in reversed(people) if not is_ours(m["sender"])), people[-1]["sender"])
        person = store.get(f"person:{customer}") or {"name": customer}
        due = first + timedelta(hours=hours[priority])
        waiting.append({
            "conversation": thread, "subject": people[0]["name"], "from": person["name"], "email": customer,
            "priority": priority, "why": hints, "waiting_since": about[0]["date"],
            "hours_waiting": max(0, round((now - first).total_seconds() / 3600)), "reply_due": due.isoformat(timespec="minutes"),
            "overdue": due < now, "unanswered_messages": len(unanswered), "other_conversations": seen.get(customer, 1) - 1,
            "status": "reopened" if newer and ticket.get("status") in ("closed", "waiting on customer") else ticket.get("status", "new"),
            **{k: ticket[k] for k in ("topic", "owner", "note") if ticket.get(k)},
            **next(({"sender_check": m["sender_check"]} for m in about if "sender_check" in m), {}),
            "text": text[:1500] + ("..." if len(text) > 1500 else ""), "message_ids": [m["id"] for m in about],
        })
    waiting.sort(key=lambda w: (PRIORITY.index(w["priority"]), w["reply_due"]))
    return {
        "as_of": now.isoformat(timespec="minutes"), "last_sync": store.meta("last_sync"),
        "waiting": len(waiting), "overdue": sum(w["overdue"] for w in waiting),
        "by_priority": {p: sum(w["priority"] == p for w in waiting) for p in PRIORITY},
        "conversations": waiting[:limit], "not_shown": max(0, len(waiting) - limit), "answered_or_set_aside": set_aside,
        "older_unanswered": older,
        **({} if matched else {"warning": f"No mail {f'to or from {mailbox}' if mailbox else 'at all'} was found up to this time. Check the "
                                          "address and that its mail was imported. This doesn't mean nobody is waiting."}),
        "automated": automated[-15:], "automated_total": len(automated), "topics": topics, "reply_within_hours": hours,
        "note": "Priorities are guesses from wording, mostly English, so read each message and correct them with update_support. "
                "If not_shown isn't 0, raise limit, because an urgent message can be worded calmly. "
                "older_unanswered counts people who wrote before the days searched. Mail that "
                "arrived after last_sync isn't here. Hours run through nights and weekends. A website form can send mail "
                "from an automatic address, so look through the automated list for real requests.",
    }


def update(store: Store, conversation: str, status: str, priority: str | None, topic: str, owner: str, note: str) -> dict:
    mails = [m for m in store.of_type("message") if m["thread"] == conversation and "channel" not in m]
    if not mails:
        raise Problem(f"No email conversation has the id {conversation!r}. support_queue lists them.")
    id = f"ticket:{conversation}"
    old = store.get(id) or {}
    # The subject stays out of it, so disconnecting a mailbox leaves none of its text behind.
    store.put(id, "ticket", "Support conversation", None, origin="user", status=status,
              priority=priority or old.get("priority"), topic=topic.strip().lower() or old.get("topic", ""),
              owner=owner.strip() or old.get("owner", ""), note=note.strip() or old.get("note", ""),
              as_of=max(m["date"] for m in mails), seen=[m["id"] for m in mails])
    return store.get(id)
