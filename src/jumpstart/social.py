"""Social media: how posts did, what to post next, and a content calendar.

Results come from the CSV exports that Facebook, Instagram, LinkedIn and most
scheduling tools offer, saved in social/. Nothing here can publish a post.
"""

from __future__ import annotations

import csv
import re
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

from .store import Store, words
from .work import Problem, day

# Column names used by common exports, in order of preference.
COLUMNS = {
    "date": ("date", "publish time", "published", "created date", "posted at", "time", "post date"),
    "platform": ("platform", "network", "channel"),
    "text": ("text", "caption", "post title", "title", "description", "post", "message", "update"),
    "topic": ("topic", "tag", "tags", "campaign"),
    "impressions": ("impressions", "views", "reach"),
    "likes": ("likes", "reactions", "favorites"),
    "comments": ("comments", "replies"),
    "shares": ("shares", "reposts", "retweets"),
    "saves": ("saves", "bookmarks"),
    "clicks": ("clicks", "link clicks", "total clicks"),
}
NUMBERS = ("impressions", "likes", "comments", "shares", "saves", "clicks")
FORMATS = ("%m/%d/%Y %H:%M", "%m/%d/%Y", "%m/%d/%Y %I:%M %p", "%Y-%m-%d %H:%M", "%b %d, %Y", "%B %d, %Y")
STATUSES = ("idea", "draft", "approved", "posted", "dropped")


def read_day(text: str) -> date | None:
    try:
        return datetime.fromisoformat(text.strip().replace("Z", "+00:00")).date()
    except ValueError:
        pass
    for pattern in FORMATS:
        try:
            return datetime.strptime(text.strip(), pattern).date()
        except ValueError:
            continue
    return None


def load(workspace: Path) -> tuple[list[dict], list[str]]:
    posts, warnings, seen = [], [], set()
    base = workspace / "social"
    for file in sorted(base.glob("*.csv")) if base.is_dir() else []:
        with file.open(newline="", encoding="utf-8-sig", errors="replace") as handle:
            rows = [{(k or "").strip().lower(): (v or "").strip() for k, v in r.items() if isinstance(v, str)}
                    for r in csv.DictReader(handle)]
        if not rows:
            continue
        found = {ours: next((c for c in names if c in rows[0]), None) for ours, names in COLUMNS.items()}
        if not found["date"] or not found["text"]:
            warnings.append(f"Skipped {file.name}: no date or text column was found. Its columns are: {', '.join(rows[0])}.")
            continue
        for number, row in enumerate(rows, 2):
            posted = read_day(row.get(found["date"], ""))
            if not posted:
                warnings.append(f"Skipped line {number} of {file.name}: the date can't be read.")
                continue
            post = {"date": posted.isoformat(), "text": row.get(found["text"], ""),
                    "platform": (row.get(found["platform"] or "", "") or file.stem.split("-")[0]).title(),
                    "topic": row.get(found["topic"] or "", "").lower()}
            for name in NUMBERS:
                digits = re.sub(r"[,\s]", "", row.get(found[name] or "", ""))
                post[name] = int(float(digits)) if re.fullmatch(r"\d+(\.\d+)?", digits) else None
            key = (post["date"], post["platform"], post["text"])
            if key in seen:  # the same post in two overlapping exports
                continue
            seen.add(key)
            post["engagements"] = sum(post[n] or 0 for n in NUMBERS[1:])
            posts.append(post)
    return posts, warnings


def summary(posts: list[dict]) -> dict:
    """Totals and a rate that only counts posts whose export says how many people saw them."""
    counted = [p for p in posts if p["impressions"]]
    seen = sum(p["impressions"] for p in counted)
    return {
        "posts": len(posts), "engagements": sum(p["engagements"] for p in posts), "impressions": seen,
        "engagement_rate_percent": round(100 * sum(p["engagements"] for p in counted) / seen, 2) if seen else None,
    }


def grouped(posts: list[dict], key) -> dict:
    groups: dict[str, list] = {}
    for post in posts:
        groups.setdefault(key(post), []).append(post)
    return {k: summary(v) for k, v in sorted(groups.items())}


def report(workspace: Path, start: str, end: str) -> dict:
    first, last = day(start, "Start"), day(end, "End")
    if last < first:
        raise Problem("The period ends before it starts.")
    posts, warnings = load(workspace)
    if not posts:
        raise Problem(" ".join(warnings) or "There are no post results yet. Add a CSV export to the social folder.")
    length = (last - first).days + 1
    before = (first - timedelta(days=length)).isoformat(), (first - timedelta(days=1)).isoformat()
    now = [p for p in posts if first.isoformat() <= p["date"] <= last.isoformat()]
    earlier = [p for p in posts if before[0] <= p["date"] <= before[1]]

    def rate(post):
        return post["engagements"] / post["impressions"] if post["impressions"] else 0

    return {
        "period": f"{first} to {last}", "total": summary(now),
        "previous_period": {"period": f"{before[0]} to {before[1]}", **summary(earlier)},
        "by_platform": grouped(now, lambda p: p["platform"]),
        "by_topic": grouped([p for p in now if p["topic"]], lambda p: p["topic"]),
        "by_weekday": grouped(now, lambda p: date.fromisoformat(p["date"]).strftime("%A")),
        "best_by_rate": sorted((p for p in now if p["impressions"]), key=rate, reverse=True)[:3],
        "most_engagements": sorted(now, key=lambda p: -p["engagements"])[:3],
        "warnings": warnings,
        "note": "Groups with fewer than about ten posts show what happened, not what works. Platforms count views and "
                "engagement differently, so compare a platform with itself.",
    }


def idea_material(store: Store, workspace: Path, start: date, days: int) -> dict:
    """What the organization could post about: its facts, coming dates, and topics that did well or went quiet."""
    end = start + timedelta(days=days - 1)
    posts, _ = load(workspace)
    recent = [p for p in posts if (start - timedelta(days=90)).isoformat() <= p["date"] < start.isoformat()]
    said = [set(words(p["text"])) for p in recent]
    planned = [set(words(p["name"])) for p in store.of_type("post") if p["status"] != "dropped"]
    facts = []
    for row in store.db.execute(
        "SELECT c.text AS text, n.* FROM chunks c JOIN nodes n ON n.id = c.node_id WHERE n.type = 'document' "
        "AND json_extract(n.props, '$.kind') = 'document' ORDER BY n.id, c.rowid"
    ):
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", row["text"]):
            if not re.search(r"\d", sentence) or not 30 <= len(sentence) <= 260:
                continue
            terms = set(words(sentence))
            if terms and not any(len(terms & used) / len(terms) > 0.6 for used in said + planned):
                facts.append({"fact": sentence.strip().lstrip("-* "), "source": row["name"], "id": row["id"]})
    topics = grouped([p for p in recent if p["topic"]], lambda p: p["topic"])
    last_used = {}
    for post in posts:
        if post["topic"] and post["date"] < start.isoformat():
            last_used[post["topic"]] = max(post["date"], last_used.get(post["topic"], ""))
    return {
        "from": start.isoformat(), "to": end.isoformat(),
        "facts_not_posted_lately": facts[:15],
        "coming_up": [{"name": e["name"], "when": e["date"], "id": e["id"]}
                      for e in store.of_type("event", start.isoformat(), end.isoformat())][:20],
        "topics_last_90_days": topics, "topic_last_used": last_used,
        "already_planned": calendar(store, start, days),
        "note": "Calendar entries and documents can be private. Ask before using a meeting, a funder's or partner's "
                "name, a contract, or anything about a person who gets services. Mail and Slack are left out on purpose.",
    }


def calendar(store: Store, start: date, days: int) -> list[dict]:
    end = start + timedelta(days=days - 1)
    return [p for p in store.of_type("post", start.isoformat(), end.isoformat()) if p["status"] != "dropped"]


def plan_post(store: Store, when: str, platform: str, text: str, topic: str, status: str, source: str | None,
              post_id: str | None) -> dict:
    if status not in STATUSES:
        raise Problem(f"Status must be one of: {', '.join(STATUSES)}.")
    if not text.strip():
        raise Problem("The post needs some text, even if it is only an idea.")
    planned = day(when, "Date").isoformat()
    if post_id and (store.get(post_id) or {}).get("type") != "post":
        raise Problem(f"No planned post has the id {post_id!r}.")
    if source and not store.get(source):
        raise Problem(f"Nothing has the id {source!r}, so it can't be the source.")
    id = post_id or f"post:{uuid.uuid4().hex[:10]}"
    first = " ".join(text.split())
    store.put(id, "post", first[:80], planned, origin="user", text=text.strip(), platform=platform.strip().title(),
              topic=topic.strip().lower(), status=status)
    if source:
        store.link(id, "based on", source, "user")
    return store.get(id)
