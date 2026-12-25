"""Finding federal grants on Grants.gov and checking a grant budget."""

from __future__ import annotations

import re
from datetime import datetime
from html import unescape
from pathlib import Path

import requests

from .ingest import read_rows, slug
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


def find(keywords: str, applicant: str, limit: int, forecasted: bool, post=None) -> dict:
    if not keywords.strip():
        raise Problem("Give a few words about the program, such as: food access rural")
    codes = [APPLICANTS[applicant]]
    if applicant != "unrestricted":
        codes.append(APPLICANTS["unrestricted"])
    data = ask("search2", {"keyword": keywords.strip(), "eligibilities": "|".join(codes), "rows": limit,
                           "oppStatuses": "forecasted|posted" if forecasted else "posted"}, post)
    return {
        "matches": data.get("hitCount", 0),
        "grants": [{"id": h["id"], "number": h.get("number"), "title": unescape(h.get("title", "")),
                    "agency": h.get("agency") or h.get("agencyName"), "status": h.get("oppStatus"),
                    "opens": iso(h.get("openDate")), "closes": iso(h.get("closeDate")),
                    "link": f"https://www.grants.gov/search-results-detail/{h['id']}"}
                   for h in data.get("oppHits", [])[:limit]],
        "note": "Federal grants only. State, county and foundation funding is listed elsewhere. " + NOTICE,
    }


def detail(id: str, post=None) -> dict:
    if not id.isdigit():
        raise Problem("Use the id from find_grants, which is a number.")
    data = ask("fetchOpportunity", {"opportunityId": int(id)}, post)
    about = data.get("synopsis") or data.get("forecast") or {}
    text = re.sub(r"(?i)<(br|/p|/li|/div)[^>]*>", "\n", unescape(about.get("synopsisDesc") or about.get("forecastDesc") or ""))
    return {
        "id": id, "number": data.get("opportunityNumber"), "title": unescape(data.get("opportunityTitle") or ""),
        "closes": about.get("responseDate") or about.get("responseDateDesc"),
        "award_ceiling": about.get("awardCeiling"), "award_floor": about.get("awardFloor"),
        "cost_sharing_required": about.get("costSharing"),
        "applicants": [a.get("description") for a in about.get("applicantTypes") or []],
        "summary": re.sub(r"[ \t]+", " ", re.sub(r"<[^>]+>", " ", text)).strip()[:6000],
        "link": f"https://www.grants.gov/search-results-detail/{id}",
        "note": "Read the full announcement on Grants.gov before deciding. " + NOTICE,
    }


def check_budget(workspace: Path, file: str, ceiling: float | None, indirect_limit: float | None,
                 match_required: float | None) -> dict:
    """Add up a budget CSV (category, item, basis, requested, match) and compare it with the funder's limits."""
    base = (workspace / "budgets").resolve()
    path = (base / file).resolve()
    if not path.is_file():  # people say "the Hollis budget", not the file's full name
        near = [p for p in base.glob("*.csv") if slug(file.removesuffix(".csv")) in slug(p.stem)] if slug(file) else []
        path = near[0].resolve() if len(near) == 1 else path
    if not path.is_relative_to(base) or not path.is_file():
        there = sorted(p.name for p in base.glob("*.csv")) if base.is_dir() else []
        raise Problem(f"No budget called {file!r} in budgets/. Found: {', '.join(there) or 'none'}.")
    rows = read_rows(path)
    if not rows or not {"category", "item", "requested"} <= set(rows[0]):
        raise Problem("The budget needs the columns category, item, basis, requested and match.")
    flags, categories, seen = [], {}, set()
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
            totals[column] += amounts[column]
        name = row["category"].lower() or "uncategorized"
        categories[name] = round(categories.get(name, 0) + amounts["requested"], 2)
        if not row.get("basis"):
            flags.append(f"{label} doesn't show how its amount was worked out.")
        if (name, label.lower()) in seen:
            flags.append(f"{label} is listed twice under {name}.")
        seen.add((name, label.lower()))
    requested, match = round(totals["requested"], 2), round(totals["match"], 2)
    indirect = sum(v for k, v in categories.items() if k.startswith(("indirect", "overhead")))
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
