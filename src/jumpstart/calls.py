"""Reading RFPs, RFIs, bids and grant calls: what kind it is, its dates, rules, scoring and requirements."""

from __future__ import annotations

import re
from datetime import date

from .store import words

OBLIGATION = re.compile(r"\b(must|shall|is required to|are required to|will be required|required to submit)\b", re.I)
MONTHS = "January February March April May June July August September October November December".split()
QUESTION = re.compile(
    r"^(?:please\s+)?(describe|explain|demonstrate|summarize|outline|identify|state|attach|submit|include|list|provide|tell us|"
    r"answer|share|comment on)\b|\b(?:respondents|vendors|you) are (?:asked|invited|encouraged) to\b", re.I)
EXPECTED = re.compile(r"\b(should|are expected to|is expected to|may not|cannot|no more than|not to exceed|up to)\b", re.I)
MONTH = "|".join(f"{m[:3]}(?:{m[3:]}|t)?\\.?" if m == "September" else f"{m[:3]}(?:{m[3:]})?\\.?" for m in MONTHS)
DATE = re.compile(rf"\b({MONTH})\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b|\b(\d{{4}})-(\d\d)-(\d\d)\b|\b(\d{{1,2}})/(\d{{1,2}})/(\d{{4}})\b"
                  rf"|\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({MONTH})\s+(\d{{4}})\b", re.I)


SHORT_DATE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d\d)\b(?!/)")
NO_YEAR = re.compile(rf"\b(?=(?-i:[A-Z]))(?:{MONTH})\s+\d{{1,2}}(?:st|nd|rd|th)?\b(?!,?\s+\d{{4}})", re.I)


# What each kind of request is for, and what an answer should do.
KINDS = {
    "RFI": (r"requests? for information|\brfis?\b|sources? sought|request for (?:input|feedback)|market research",
            "A request for information. The buyer is learning what is possible before it writes an RFP. No contract is "
            "awarded, so there is nothing to win or lose yet.",
            "Answer the questions briefly from real experience, and suggest wording that would let organizations like "
            "this one compete. Explain how pricing works, but don't quote a price unless asked. Leave out trade secrets, "
            "because answers may become public. Ask to be told when the RFP comes out."),
    "RFQ": (r"requests? for quot\w+|requests? for qualifications|statements? of qualifications|\brfqs?\b",
            "A request for quotes or for qualifications. The letters RFQ mean both, so read which one this is.",
            "For quotes, price what is asked and nothing else. For qualifications, show people, past work and references, "
            "and don't give a price unless asked."),
    "bid": (r"invitations? (?:for|to) bid|requests? for bids?|\brfbs?\b|\b(?:ifb|itb)s?\b",
            "An invitation to bid. Price usually decides among bids that meet every requirement.",
            "Meet every requirement exactly as written. A missing form or a changed term can disqualify the bid."),
    "grant": (r"\bgrants?\b|notice of funding|funding opportunity|\bnofos?\b|call for applications",
              "A grant call. The funder pays for a program that serves its purpose.",
              "Follow the funder's questions and limits. The grant-writing guide covers the narrative and budget."),
    "RFP": (r"requests? for (?:proposals?|applications?)|\brfps?\b|call for proposals|solicitation",
            "A request for proposals. The buyer picks the best overall proposal, not only the lowest price.",
            "Follow its order and headings, answer every requirement, and put the most effort where the points are."),
}

RULE = re.compile(
    r"\b(received|sent|submitted|postmarked|delivered|due|emailed|mailed|uploaded)\s+(?:\w+\s+)?(?:by|before|no later than|to|via|through|in)\b|"
    r"\b(?:exceed|than|limited to|maximum of|to)\s+\w+\s+(?:\(\d+\)\s+)?(?:single-spaced |double-spaced )?pages\b|"
    r"\bpage limit\b|\bfont\b|\bspaced\b|\bcopies\b|\bPDF\b|\benvelope\b|\bsigned by\b|\blate (?:proposals|bids|responses|submissions|applications)\b", re.I)
MONEY = re.compile(r"\b(?:award|grant|contract|budget|funding|funds|price)s?\b.*\b(?:up to|exceed|no more than|maximum|between|total)\b.*\$\s?\d", re.I)

NUMBERS = {w: n for n, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
    "eighteen nineteen twenty".split())}
FLOOR = re.compile(r"\b(?:at least|minimum(?: of)?|no fewer than|(?:no|not) less than)\b|\binsurance\b", re.I)
AMOUNT = re.compile(rf"(\$)?\b(\d[\d,]*(?:\.\d+)?|{'|'.join(NUMBERS)})\b\s*(million|thousand)?\s*(per \w+|%|(?:in the )?aggregate|[a-z]+)?", re.I)
ENDS = re.compile(r"\b(?:expires?|expiring|valid|through|until|ends?|ending)\b[^.\n]{0,30}\b20\d\d\b", re.I)
LASTS = re.compile(r"\b(?:current|valid|active|maintain|insurance|certifi|licen[sc])", re.I)
FILLER = set(
    "must shall should required proposer proposers contractor vendor vendors applicant applicants respondent respondents "
    "offeror bidder proposal proposals application include including included provide provided describe offered have hold "
    "least minimum current most recent maintain any each every all other their your will may be organization".split())


def kind_of(name: str, text: str) -> str:
    """RFI, RFQ, bid, grant or RFP, from whichever the title and opening name first."""
    opening = f"{name}\n{text[:1500]}"
    found = [(m.start(), kind) for kind, (pattern, _, _) in KINDS.items() if (m := re.search(pattern, opening, re.I))]
    return min(found)[1] if found else "unclear"


def mark_headings(text: str) -> str:
    """PDFs lose their headings, so mark short title-like lines that stand between finished sentences."""
    lines, out, open_line = text.splitlines(), [], False
    for number, line in enumerate(lines):
        bare = re.sub(r"^(?:section\s+)?[\dIVX]+(?:\.\d+)*[.:)]?\s+", "", line.strip(), flags=re.I)
        big = [w for w in re.findall(r"[A-Za-z][\w'-]*", bare) if len(w) > 3]
        after = next((x.strip() for x in lines[number + 1:] if x.strip()), "")
        if (bare and not open_line and len(bare) <= 70 and big and all(w[0].isupper() for w in big)
                and not re.search(r"[.,;:?!]$|\d+ ?(?:points|pts|%)|\$|^[-*•#|]", bare) and re.match(r"[A-Z0-9(•*-]", after)):
            out.append(f"\n# {bare}\n")
            continue
        out.append(line)
        if line.strip():
            open_line = not re.search(r"[.;:?!)]$", line.strip()) and not line.lstrip().startswith("#")
        else:
            open_line = False
    return "\n".join(out)


def sentences(text: str) -> list[tuple[str, str]]:
    """(section heading, sentence) pairs."""
    out, section = [], ""
    for block in re.split(r"\n\s*\n|\n(?=\s*(?:[-*•]|\(?[a-z0-9]{1,3}[.)]|#)\s*)", text):
        block = re.sub(r"\s+", " ", block).strip()
        title = re.match(r"#+\s+(.+)", block)
        if title:
            section = title.group(1)
            continue
        block = re.sub(r"^(?:[-*•]|\(?[a-z0-9]{1,3}[.)])\s+", "", block)
        out += [(section, s.strip()) for s in re.split(r"(?<=[.;?!])\s+(?=[A-Z])", block) if s.strip()]
    return out


def month_number(name: str) -> int:
    return [m[:3] for m in MONTHS].index(name[:3].title()) + 1


def dates_in(text: str) -> list[dict]:
    found = {}
    for section, sentence in sentences(text):
        for m in DATE.finditer(sentence):
            try:
                if m[1]:
                    value = date(int(m[3]), month_number(m[1]), int(m[2]))
                elif m[11]:
                    value = date(int(m[12]), month_number(m[11]), int(m[10]))
                elif m[4]:
                    value = date(int(m[4]), int(m[5]), int(m[6]))
                else:
                    value = date(int(m[9]), int(m[7]), int(m[8]))
            except ValueError:
                continue
            found.setdefault((value, sentence), {"date": value.isoformat(), "text": sentence[:240]})
        for m in SHORT_DATE.finditer(sentence):
            try:
                value = date(2000 + int(m[3]), int(m[1]), int(m[2]))
            except ValueError:
                continue
            found.setdefault((value, sentence), {"date": value.isoformat(), "text": sentence[:240]})
    return sorted(found.values(), key=lambda d: d["date"])


def dates_without_a_year(text: str) -> list[str]:
    return list(dict.fromkeys(sentence[:240] for _, sentence in sentences(text) if NO_YEAR.search(sentence)))


def scoring(text: str) -> list[dict]:
    """How the answer will be scored, where the call gives points or percentages."""
    found = []
    for line in text.splitlines():
        m = re.match(r"\W*(.{3,90}?)[\s:(|.–—-]*\b(\d{1,3})\s*(?:points?|pts)\b", line, re.I)
        if not m and re.search(r"evaluat|scor|criteri|weight", text[max(0, text.find(line) - 600):text.find(line)], re.I):
            m = re.match(r"\W*([A-Z][^.$]{3,90}?)[\s:(|.–—-]*\b(\d{1,3})\s*(?:%|percent)\W*$", line)
        if m and 0 < int(m[2]) <= 100:
            found.append({"item": re.sub(r"\s*(?:up to|is worth|worth|maximum(?: of)?)$", "", m[1].strip(), flags=re.I), "points": int(m[2])})
    return found


def amounts(text: str) -> list[tuple[float, str, str]]:
    """(value, unit, as written). Dollar amounts and counts never share a unit."""
    out = []
    for m in AMOUNT.finditer(text):
        value = NUMBERS.get(m[2].lower()) if m[2].lower() in NUMBERS else float(m[2].replace(",", ""))
        value *= {"million": 1e6, "thousand": 1e3}.get((m[3] or "").lower(), 1)
        after = (m[4] or "").lower().removeprefix("in the ")
        unit = ("$ " + after if after.startswith("per ") or after == "aggregate" else "$") if m[1] else after.rstrip("s")
        out.append((value, unit, m[0].strip() if not m[1] or unit != "$" else f"${m[2]}{' ' + m[3] if m[3] else ''}"))
    return out


def shortfalls(requirement: str, passage: str) -> list[str]:
    """Amounts in a passage that are lower than the least the requirement accepts."""
    floor = FLOOR.search(requirement)
    if not floor:
        return []
    have, out = amounts(passage), []
    for need, unit, asked in amounts(requirement[floor.start():]):
        same = [h for h in have if h[1] == unit] if unit != "$" else [h for h in have if h[1].startswith("$")]
        best = max(same, default=None)
        if unit and best and best[0] < need:
            out.append(f"Asks for {asked}. This passage says {best[2]}.")
    return out


def not_mentioned(requirement: str, passages: str) -> list[str]:
    there = {w[:5] for w in words(passages)}
    return [w for w in words(requirement) if w not in FILLER and w not in NUMBERS and not w[0].isdigit() and w[:5] not in there][:6]
