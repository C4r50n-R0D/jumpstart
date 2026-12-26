"""Finding federal grants on Grants.gov and checking a grant budget."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from html import unescape
from pathlib import Path

import requests

from .ingest import read_day, read_rows, slug, split_numbers
from .work import Problem

API = "https://api.grants.gov/v1/api/"
APPLICANTS = {"nonprofit 501(c)(3)": "12", "other nonprofit": "13", "small business": "23", "unrestricted": "99"}
NOTICE = ("This product uses the Grants.gov API but is not endorsed or certified by the U.S. Department of Health "
          "and Human Services.")


def ask(path: str, body: dict, post=None) -> dict:
    try:
        reply = (post or requests.post)(API + path, json=body, timeout=30)
        reply.raise_for_status()
        data = reply.json()
    except (requests.RequestException, ValueError) as error:
        raise Problem("Grants.gov could not be reached. Check the internet connection and try again in a few minutes. "
                      f"({type(error).__name__})") from error
    if data.get("errorcode"):
        raise Problem(f"Grants.gov refused the request: {data.get('msg')}")
    return data.get("data") or {}


def iso(text: str | None) -> str | None:
    try:
        return datetime.strptime(text or "", "%m/%d/%Y").date().isoformat()
    except ValueError:
        return text or None


SMALL = {"a", "an", "and", "at", "for", "from", "in", "of", "on", "or", "the", "to", "with"}


def find(keywords: str, applicant: str, limit: int, forecasted: bool, post=None, today: date | None = None) -> dict:
    """Grants that contain every word first. Grants.gov itself returns anything with any one of the words."""
    asked = keywords.strip()
    if not asked:
        raise Problem("Give a few words about the program, such as: food access rural")
    codes = [APPLICANTS[applicant]]
    if applicant != "unrestricted":
        codes.append(APPLICANTS["unrestricted"])
    old = ((today or date.today()) - timedelta(days=365)).isoformat()
    skipped: set[str] = set()

    def look(query: str, words: str) -> tuple[int, list[dict]]:
        data = ask("search2", {"keyword": query, "eligibilities": "|".join(codes), "rows": 200,
                               "oppStatuses": "forecasted|posted" if forecasted else "posted"}, post)
        found = []
        for h in data.get("oppHits") or []:
            opens = iso(h.get("openDate"))
            if h.get("oppStatus") == "forecasted" and opens and opens < old:  # announced long ago, never opened
                skipped.add(h["id"])
                continue
            found.append({"id": h["id"], "number": h.get("number"), "title": unescape(h.get("title", "")),
                          "agency": h.get("agency") or h.get("agencyName"), "status": h.get("oppStatus"),
                          "opens": opens, "closes": iso(h.get("closeDate")), "words_matched": words,
                          "link": f"https://www.grants.gov/search-results-detail/{h['id']}"})
        return data.get("hitCount", 0), found

    def in_title(grant: dict) -> int:
        title = [w.lower() for w in re.findall(r"[\w'-]+", grant["title"])]
        return sum(any(w.startswith(term.lower()[:5]) for w in title) for term in terms)

    terms = [w for w in re.findall(r"[\w'-]+", asked) if w.lower() not in SMALL]
    own_rules = '"' in asked or re.search(r"\b(AND|OR|NOT)\b", asked)
    if own_rules or len(terms) < 2:
        matches, grants = look(asked, "as asked")
        loose = None
    else:
        matches, grants = look(" AND ".join(f'"{w}"' for w in terms), "all")
        loose = None
        if len(grants) < min(limit, 3):
            loose, more = look(" ".join(terms), "any")
            have = {g["id"] for g in grants}
            grants += [g for g in more if g["id"] not in have and in_title(g)]
        grants.sort(key=lambda g: (-in_title(g), g["words_matched"] != "all"))  # a word in the title says the most
    out = {"matches": matches, "grants": grants[:limit]}
    if loose is not None:
        out["matches_with_any_word"] = loose
    if not grants:
        out["result"] = "No close matches."
    if skipped:
        out["old_forecasts_left_out"] = len(skipped)
    return out | {"note": "Grants marked 'any' contain only some of the words, with at least one in the title. Matching "
                          "words don't make a grant a fit. If little fits, try other words once or twice, then say so. Federal grants only. State, county and foundation "
                          "funding is listed elsewhere, and some federal money only reaches local groups through the "
                          "state. " + NOTICE}


def detail(id: str, post=None) -> dict:
    if not re.fullmatch(r"[0-9]{1,12}", id):
        raise Problem("Use the id from find_grants, which is a number.")
    data = ask("fetchOpportunity", {"opportunityId": int(id)}, post)
    about = data.get("synopsis") or data.get("forecast") or {}
    text = re.sub(r"(?i)<(br|/p|/li|/div)[^>]*>", "\n", unescape(about.get("synopsisDesc") or about.get("forecastDesc") or ""))
    closes = about.get("responseDate") or about.get("responseDateDesc")
    day = read_day(" ".join(str(closes or "").split()[:3]))
    return {
        **({"warning": f"The closing date has passed ({day})."} if day and day < date.today() else {}),
        "id": id, "number": data.get("opportunityNumber"), "title": unescape(data.get("opportunityTitle") or ""),
        "closes": closes,
        "award_ceiling": about.get("awardCeiling"), "award_floor": about.get("awardFloor"),
        "cost_sharing_required": about.get("costSharing"),
        "applicants": [a.get("description") for a in about.get("applicantTypes") or []],
        "summary": re.sub(r"[ \t]+", " ", re.sub(r"<[^>]+>", " ", text)).strip()[:6000],
        "link": f"https://www.grants.gov/search-results-detail/{id}",
        "note": "Read the full announcement on Grants.gov before deciding. " + NOTICE,
    }


def worked_out(basis: str) -> float | None:
    """What a basis such as '20 hours x 48 weeks x $24' comes to, or None if it isn't plain multiplication."""
    parts = [re.findall(r"\d[\d,]*(?:\.\d+)?", part) for part in re.split(r"\s+x\s+|\s*[×*]\s*", basis, flags=re.I)]
    if len(parts) < 2 or "%" in basis or any(len(numbers) != 1 for numbers in parts):
        return None
    out = 1.0
    for numbers in parts:
        out *= float(numbers[0].replace(",", ""))
    return out


INDIRECT = re.compile(r"\b(indirect|overhead|f\s*&\s*a|facilities (?:and|&) admin\w*|de minimis)\b", re.I)
TOTAL = re.compile(r"\s*(?:grand |sub|sub-|project |budget )?totals?\b(?: (?:requested|request|costs?|budget|project.*|direct.*))?\s*:?\s*", re.I)


def check_budget(workspace: Path, file: str, ceiling: float | None, indirect_limit: float | None,
                 match_required: float | None) -> dict:
    """Add up a budget CSV (category, item, basis, requested, match) and compare it with the funder's limits."""
    base = (workspace / "budgets").resolve()
    file = re.sub(r"^\.?/?budgets/", "", file.strip())
    path = (base / file).resolve()
    if not path.is_file():  # people say "the Hollis budget", not the file's full name
        asked = set(slug(file.removesuffix(".csv")).split("-")) - {"", "budget", "grant", "the", "for"}
        near = [p for p in base.glob("*.csv") if asked & set(slug(p.stem).split("-"))]
        path = near[0].resolve() if len(near) == 1 else path
    if not path.is_relative_to(base) or not path.is_file():
        there = sorted(p.name for p in base.glob("*.csv")) if base.is_dir() else []
        raise Problem(f"No budget called {file!r} in budgets/. Found: {', '.join(there) or 'none'}.")
    rows = read_rows(path)
    if not rows or not {"category", "item", "requested"} <= set(rows[0]):
        raise Problem("The budget needs the columns category, item, basis, requested and match.")
    split = split_numbers(path)
    if split:
        raise Problem(f"Line {split[0]} of {path.name} has more cells than the headings. An amount with a comma, such as 1,200, "
                      "needs quotation marks around it or no comma.")
    flags, categories, seen, stated = [], {}, set(), []
    totals = {"requested": 0.0, "match": 0.0}
    for number, row in enumerate(rows, 2):
        label = row["item"] or f"Line {number}"
        amounts = {}
        for column in totals:
            text = row.get(column, "").replace("$", "").replace(",", "")
            try:
                amounts[column] = float(text or 0)
            except ValueError:
                raise Problem(f"Line {number} ({label}) has a {column} amount that can't be read: {text!r}.") from None
            if not 0 <= amounts[column] < float("inf"):
                raise Problem(f"Line {number} ({label}) has a {column} amount that isn't valid: {text}.")
        if TOTAL.fullmatch(row["item"]) or (not row["item"] and TOTAL.fullmatch(row["category"])):
            stated.append((row["item"] or row["category"], amounts["requested"]))  # adding it in would count everything twice
            continue
        for column in totals:
            totals[column] += amounts[column]
        name = row["category"].lower() or "uncategorized"
        categories[name] = round(categories.get(name, 0) + amounts["requested"], 2)
        if not row.get("basis"):
            flags.append(f"{label} doesn't show how its amount was worked out.")
        sum_ = worked_out(row.get("basis", ""))
        if sum_ is not None and all(abs(sum_ - a) > 1 for a in (*amounts.values(), sum(amounts.values()))):
            flags.append(f"{label}: {row['basis']} works out to ${sum_:,.2f}, but the line says ${sum(amounts.values()):,.2f}.")
        if (name, label.lower()) in seen:
            flags.append(f"{label} is listed twice under {name}.")
        seen.add((name, label.lower()))
    requested, match = round(totals["requested"], 2), round(totals["match"], 2)
    for label, amount in stated:
        if not re.match("sub", label.strip(), re.I) and "direct" not in label.lower() and abs(amount - requested) > 1:
            flags.append(f"The file's own {label.lower()} is ${amount:,.2f}, but its lines add up to ${requested:,.2f}.")
    indirect = sum(v for k, v in categories.items() if INDIRECT.search(k))
    if indirect_limit is not None and not any(map(INDIRECT.search, categories)):
        flags.append("No category is named indirect or overhead, so the indirect limit wasn't checked. Ask which lines are indirect.")
    direct = requested - indirect
    rate = round(100 * indirect / direct, 1) if direct else 0.0
    if ceiling is not None and requested > ceiling:
        flags.append(f"The request is ${requested - ceiling:,.2f} over the ${ceiling:,.2f} limit.")
    if indirect_limit is not None and rate > indirect_limit:
        flags.append(f"Indirect costs are {rate}% of direct costs. The limit given is {indirect_limit}%.")
    if match_required is not None and match < requested * match_required / 100:
        flags.append(f"Match is ${match:,.2f}. {match_required}% of the request is "
                     f"${requested * match_required / 100:,.2f}.")
    return {"file": path.name, "requested": requested, "match": match, "project_total": round(requested + match, 2),
            "by_category": categories, "indirect_percent_of_direct": rate, "flags": flags,
            "note": "Indirect is measured against all requested direct costs, and match against the request. Funders "
                    "define both differently, so compare with the call. The amounts were added up, not judged."}
