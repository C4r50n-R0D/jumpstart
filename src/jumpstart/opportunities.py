"""Finding open RFPs, RFIs and bids.

Each public list is copied whole to this computer and searched here, so what
the person looks for is never sent anywhere. Federal notices come from the file
SAM.gov publishes every day. A few states, counties and cities publish theirs as
open data. The rest only have websites, so those are returned as links.
"""

from __future__ import annotations

import csv
import io
import re
import sqlite3
import sys
import threading
import time
from collections import defaultdict
from collections.abc import Iterable, Iterator
from datetime import date, datetime, timedelta, timezone
from html import unescape
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from .store import words
from .work import Problem

FEDERAL = "https://s3.amazonaws.com/falextracts/Contract%20Opportunities/datagov/ContractOpportunitiesFullCSV.csv"
FRESH = timedelta(hours=20)
WAIT = 45  # seconds a search waits for a download before saying it's still running
NOT_OPEN = ("Award Notice", "Justification", "Justification and Approval (J&A)", "Sale of Surplus Property")

# Lists that governments publish as open data. Every field name was read from the live data in December 2026.
OPEN_DATA = {
    "Delaware": dict(level="state", state="DE", site="data.delaware.gov", id="2hnj-zwix", due="deadlinedate",
                     title="contracttitle", number="contractnumber", buyer="agencycode", posted="opendate", link="bidurl"),
    "Montgomery County, Maryland": dict(
        level="county", state="MD", site="data.montgomerycountymd.gov", id="eeq6-nnwe", due="closingdate", title="description",
        number="number", buyer="department", posted="issuancedate", type="type", where="status='Active'",
        page="https://data.montgomerycountymd.gov/Government/Solicitations/eeq6-nnwe/data"),
    "Los Angeles city and county": dict(
        level="county", state="CA", site="data.lacity.org", id="hf3r-utnq", due="closedate", title="title", number="rampid",
        buyer="department", posted="bidpost", type="type", link="url", utc="America/Los_Angeles"),
    "San Francisco city and county": dict(
        level="county", state="CA", site="data.sf.gov", id="eshn-8t3a", due="due_date", title="title", number="event_id",
        buyer="department", posted="open_date", type="category", link="sfcitypartner_link"),
    "New York City": dict(
        level="city", state="NY", site="data.cityofnewyork.us", id="dg92-zbpx", due="due_date", title="short_title", number="pin",
        buyer="agency_name", posted="start_date", type="selection_method_description", text="additional_description_1",
        where="section_name='Procurement' AND type_of_notice_description='Solicitation'",
        page="https://a856-cityrecord.nyc.gov/RequestDetail/{request_id}"),
}

# Each state's own bid site. These are links to open, not something this program can search.
PORTALS = {
    "AL": ("Alabama Buys", "https://alabamabuys.gov/"),
    "AK": ("Alaska Online Public Notices", "https://aws.state.ak.us/OnlinePublicNotices/"),
    "AZ": ("Arizona Procurement Portal", "https://app.az.gov/"),
    "AR": ("Arkansas bid opportunities", "https://sas.arkansas.gov/procurement/bid-opportunities/"),
    "CA": ("Cal eProcure", "https://caleprocure.ca.gov/"),
    "CO": ("Colorado Vendor Self Service", "https://vss.state.co.us/"),
    "CT": ("CTsource", "https://portal.ct.gov/das/ctsource"),
    "DC": ("DC Office of Contracting and Procurement", "https://contracts.ocp.dc.gov/solicitations/search"),
    "DE": ("Delaware MyMarketplace", "https://mmp.delaware.gov/"),
    "FL": ("MyFloridaMarketPlace", "https://vendor.myfloridamarketplace.com/"),
    "GA": ("Georgia Procurement Registry", "https://ssl.doas.state.ga.us/gpr/"),
    "HI": ("Hawaii HANDS", "https://hands.ehawaii.gov/"),
    "ID": ("Idaho Division of Purchasing", "https://purchasing.idaho.gov/"),
    "IL": ("Illinois BidBuy", "https://www.bidbuy.illinois.gov/"),
    "IN": ("Indiana Department of Administration", "https://www.in.gov/idoa/procurement/"),
    "IA": ("Iowa Bid Opportunities", "https://bidopportunities.iowa.gov/"),
    "KS": ("Kansas Procurement and Contracts", "https://admin.ks.gov/offices/procurement-contracts/"),
    "KY": ("Kentucky Vendor Self Service", "https://vss.ky.gov/"),
    "LA": ("Louisiana LaPAC", "https://wwwcfprd.doa.louisiana.gov/osp/lapac/pubmain.cfm"),
    "ME": ("Maine Procurement Services", "https://www.maine.gov/dafs/bbm/procurementservices/vendors"),
    "MD": ("eMaryland Marketplace Advantage", "https://emma.maryland.gov/"),
    "MA": ("COMMBUYS", "https://www.commbuys.com/"),
    "MI": ("Michigan SIGMA Vendor Self Service", "https://sigma.michigan.gov/"),
    "MN": ("Minnesota Office of State Procurement", "https://mn.gov/admin/osp/"),
    "MS": ("Mississippi contract and bid search", "https://www.ms.gov/dfa/contract_bid_search/"),
    "MO": ("MissouriBUYS", "https://missouribuys.mo.gov/"),
    "MT": ("Montana eMACS", "https://spb.mt.gov/emacs-resources"),
    "NE": ("Nebraska bid opportunities", "https://das.nebraska.gov/materiel/bid-opportunities.html"),
    "NV": ("NevadaEPro", "https://nevadaepro.com/"),
    "NH": ("New Hampshire bids", "https://apps.das.nh.gov/NHProcurement/Bid"),
    "NJ": ("NJSTART", "https://www.njstart.gov/"),
    "NM": ("New Mexico State Purchasing", "https://www.generalservices.state.nm.us/state-purchasing/"),
    "NY": ("New York State Contract Reporter", "https://www.nyscr.ny.gov/"),
    "NC": ("North Carolina eVP", "https://evp.nc.gov/"),
    "ND": ("NDBuys", "https://www.omb.nd.gov/doing-business-state/procurement/ndbuys"),
    "OH": ("OhioBuys", "https://ohiobuys.ohio.gov/"),
    "OK": ("Oklahoma Central Purchasing", "https://oklahoma.gov/omes/divisions/central-purchasing.html"),
    "OR": ("OregonBuys", "https://oregonbuys.gov/"),
    "PA": ("Pennsylvania eMarketplace", "https://www.emarketplace.state.pa.us/"),
    "RI": ("Rhode Island Division of Purchases", "https://ridop.ri.gov/"),
    "SC": ("South Carolina Business Opportunities", "https://scbo.sc.gov/"),
    "SD": ("South Dakota Procurement Management", "https://boa.sd.gov/central-services/procurement-management/"),
    "TN": ("Tennessee Central Procurement Office", "https://www.tn.gov/generalservices/procurement.html"),
    "TX": ("Texas Electronic State Business Daily", "https://www.txsmartbuy.gov/esbd"),
    "UT": ("Utah Public Procurement Place", "https://utah.bonfirehub.com/"),
    "VT": ("Vermont Business Registry and Bid System", "https://www.vermontbusinessregistry.com/"),
    "VA": ("Virginia eVA", "https://eva.virginia.gov/"),
    "WA": ("Washington WEBS", "https://pr-webs-vendor.des.wa.gov/"),
    "WV": ("West Virginia OASIS", "https://www.wvoasis.gov/"),
    "WI": ("Wisconsin VendorNet", "https://vendornet.wi.gov/"),
    "WY": ("Wyoming purchasing", "https://ai.wyo.gov/divisions/general-services/purchasing"),
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS lists (source TEXT PRIMARY KEY, fetched TEXT);
CREATE TABLE IF NOT EXISTS notices (id TEXT PRIMARY KEY, source TEXT, level TEXT, state TEXT, kind TEXT, title TEXT,
  number TEXT, buyer TEXT, posted TEXT, due TEXT, set_aside TEXT, place TEXT, link TEXT, text TEXT);
CREATE VIRTUAL TABLE IF NOT EXISTS found USING fts5(title, buyer, text, id UNINDEXED, source UNINDEXED, tokenize='porter unicode61');
"""
COLUMNS = ("id", "source", "level", "state", "kind", "title", "number", "buyer", "posted", "due", "set_aside", "place", "link", "text")


def notice_kind(said: str, text: str = "") -> str:
    """What the list calls it, or failing that the description. 'solicitation' when neither says."""
    for words_ in (said, text[:2000]):
        if re.search(r"requests? for information|\brfis?\b|sources sought", words_, re.I):
            return "RFI"
        if re.search(r"requests? for (?:quot|qualif)|\brfqs?\b", words_, re.I):
            return "RFQ"
        if re.search(r"requests? for bids?|\brfbs?\b|invitations? (?:for|to) bid|\b(?:ifb|itb)s?\b|sealed bids?", words_, re.I):
            return "bid"
        if re.search(r"requests? for proposals?|\brfps?\b|sealed proposals?", words_, re.I):
            return "RFP"
    return "solicitation"


def plain(text: str, size: int) -> str:
    text = re.sub(r"<[^>]+>", " ", unescape(text or ""))
    return re.sub(r"\s+", " ", text).strip()[:size]


# -- reading the lists -------------------------------------------------------


def federal(lines: Iterable[str], today: date) -> Iterator[dict]:
    """Open notices in SAM.gov's daily file. It's newest first, so the first copy of an amended notice is the latest."""
    csv.field_size_limit(min(sys.maxsize, 2**31 - 1))
    seen = set()
    for row in csv.DictReader(lines):
        due, type_ = row["ResponseDeadLine"] or "", row["Type"]
        if due[:10] < today.isoformat() or type_ in NOT_OPEN:
            continue
        key = (row["Sol#"] or row["NoticeId"], row["Title"])
        if key in seen:
            continue
        seen.add(key)
        text = plain(row["Description"], 6000)
        kind = "RFI" if type_ == "Sources Sought" else notice_kind(row["Title"], text)
        if type_ == "Presolicitation":
            kind = "coming soon"
        elif type_ == "Special Notice" and kind != "RFI":
            kind = "notice"
        aside = "" if row["SetASide"].startswith("No Set") else row["SetASide"]
        yield {"id": f"federal:{row['NoticeId']}", "source": "Federal (SAM.gov)", "level": "federal", "state": row["PopState"],
               "kind": kind, "title": row["Title"], "number": row["Sol#"], "posted": row["PostedDate"][:10], "due": due,
               "buyer": " / ".join(dict.fromkeys(p for p in (row["Department/Ind.Agency"], row["Sub-Tier"]) if p)),
               "set_aside": aside, "place": ", ".join(p for p in (row["PopCity"], row["PopState"]) if p) or "not listed, so check the notice",
               "link": row["Link"], "text": text}


def open_data(name: str, today: date, get) -> list[dict]:
    source = OPEN_DATA[name]
    where = f"{source['due']} >= '{today.isoformat()}'" + (f" AND {source['where']}" if source.get("where") else "")
    reply = get(f"https://{source['site']}/resource/{source['id']}.json", params={"$where": where, "$limit": 5000}, timeout=30)
    reply.raise_for_status()

    def moment(row, field):
        text = str(row.get(source.get(field) or "") or "")
        try:
            when = datetime.fromisoformat(text)
        except ValueError:
            return ""
        if when.year > today.year + 5:  # a stand-in for "no deadline"
            return ""
        if source.get("utc"):
            when = when.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(source["utc"])).replace(tzinfo=None)
        return when.isoformat(timespec="minutes").removesuffix("T00:00")

    out = []
    for number, row in enumerate(reply.json()):
        link = row.get(source.get("link") or "")
        link = link.get("url", "") if isinstance(link, dict) else link or ""
        if not link.startswith("https://"):
            link = source.get("page", "").format_map(defaultdict(str, row))
        said, title = str(row.get(source.get("type")) or ""), plain(str(row.get(source["title"]) or ""), 400)
        if re.search(r"\bcancell?ed\b", title, re.I):
            continue
        text = plain(str(row.get(source.get("text")) or ""), 6000)
        ref = str(row.get(source["number"]) or number)
        out.append({"id": f"{source['site']}:{ref}", "source": name, "level": source["level"], "state": source["state"],
                    "kind": notice_kind(f"{said} {title}", text), "title": title, "number": ref,
                    "buyer": str(row.get(source["buyer"]) or ""), "posted": moment(row, "posted")[:10], "due": moment(row, "due"),
                    "set_aside": "", "place": name, "link": link,
                    "text": text})
    return out


# -- the copy on this computer -----------------------------------------------


class Index:
    def __init__(self, path: Path, get=None, today: date | None = None, wait: float = WAIT):
        self.path, self.get, self.day, self.wait = path, get or requests.get, today, wait
        self.running: dict[str, threading.Thread] = {}
        self.failed: dict[str, str] = {}

    def today(self) -> date:
        return self.day or date.today()

    def open(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=60)
        db.row_factory = sqlite3.Row
        db.executescript(SCHEMA)
        return db

    def fetched(self) -> dict[str, str]:
        db = self.open()
        try:
            return dict(db.execute("SELECT source, fetched FROM lists").fetchall())
        finally:
            db.close()

    def load(self, source: str) -> None:
        try:
            if source in OPEN_DATA:
                rows = open_data(source, self.today(), self.get)
            else:
                with self.get(FEDERAL, stream=True, timeout=60) as reply:
                    reply.raise_for_status()
                    reply.raw.decode_content = True
                    reply.raw.auto_close = False  # or the last read closes it under the text reader
                    rows = list(federal(io.TextIOWrapper(reply.raw, encoding="cp1252", errors="replace", newline=""), self.today()))
            db = self.open()
            try:
                with db:
                    db.execute("DELETE FROM notices WHERE source = ?", (source,))
                    db.execute("DELETE FROM found WHERE source = ?", (source,))
                    db.executemany(f"INSERT OR REPLACE INTO notices VALUES ({','.join('?' * len(COLUMNS))})",
                                   [[r[c] for c in COLUMNS] for r in rows])
                    db.execute("INSERT INTO found SELECT title, buyer, text, id, source FROM notices WHERE source = ?", (source,))
                    db.execute("INSERT OR REPLACE INTO lists VALUES (?,?)", (source, datetime.now(timezone.utc).isoformat()))
            finally:
                db.close()
            self.failed.pop(source, None)
        except Exception as error:  # reported with the results; other lists still work
            self.failed[source] = type(error).__name__

    def refresh(self, sources: list[str]) -> None:
        have, now = self.fetched(), datetime.now(timezone.utc)
        for source in sources:
            if source in have and now - datetime.fromisoformat(have[source]) < FRESH:
                continue
            if not (source in self.running and self.running[source].is_alive()):
                self.running[source] = threading.Thread(target=self.load, args=(source,), daemon=True)
                self.running[source].start()
        until = time.monotonic() + self.wait
        for source in sources:
            if source in self.running:
                self.running[source].join(max(0, until - time.monotonic()))

    def search(self, keywords: str, state: str, rfis_only: bool, limit: int) -> dict:
        state = state.strip().upper()
        if state and state not in PORTALS:
            raise Problem(f"Use a two-letter state code such as MD, not {state!r}.")
        terms = words(keywords)
        if not terms:
            raise Problem("Give one to three words about the work, such as: meals or bike safety")
        near = [name for name, s in OPEN_DATA.items() if not state or s["state"] == state]
        sources = ["Federal (SAM.gov)", *near]
        self.refresh(sources)
        have = self.fetched()
        quoted = [f'"{t}"' for t in terms]
        db = self.open()
        rules = "n.source = ? AND (n.due = '' OR substr(n.due,1,10) >= ?)" + (" AND n.kind = 'RFI'" if rfis_only else "")
        if state:  # most federal notices don't say where the work is, so those stay in
            rules += " AND n.state IN (?, '')"

        def look(source: str, query: str) -> list[dict]:
            args = [query, source, self.today().isoformat(), *([state] if state else [])]
            return [dict(r) for r in db.execute(
                "SELECT n.*, bm25(found, 10, 2, 1) AS score FROM found JOIN notices n ON n.id = found.id "
                f"WHERE found MATCH ? AND {rules} ORDER BY score", args)]

        try:
            covered, hits = [], []
            for source in sources:
                line = {"source": source, "level": OPEN_DATA.get(source, {"level": "federal"})["level"]}
                if source not in have:
                    busy = source in self.running and self.running[source].is_alive()
                    covered.append(line | {"searched": False, "why": "Still downloading. Search again in a minute." if busy
                                           else f"The list couldn't be downloaded ({self.failed.get(source, 'unknown error')})."})
                    continue
                full = look(source, " AND ".join(quoted))
                part = [] if len(terms) == 1 else [h for h in look(source, "title : (" + " OR ".join(quoted) + ")")
                                                   if h["id"] not in {f["id"] for f in full}]
                hits += [h | {"words_matched": "all"} for h in full] + [h | {"words_matched": "some"} for h in part[:4]]
                covered.append(line | {"searched": True, "matches": len(full), "copied": have[source][:10]})
                if datetime.now(timezone.utc) - datetime.fromisoformat(have[source]) > timedelta(days=2):
                    covered[-1]["warning"] = (f"This copy is from {have[source][:10]} because a newer one couldn't be downloaded. "
                                              "Newer notices and changed deadlines are missing.")
        finally:
            db.close()
        # Notices known to be in the state come before those that don't say where the work is.
        order = lambda h: (h["words_matched"] != "all", bool(state) and h["state"] != state, h["score"])  # noqa: E731
        hits.sort(key=order)
        shown = []
        # Federal lists are far bigger, so local matches keep a share of the places.
        local = [h for h in hits if h["level"] != "federal"]
        for hit in sorted((local[:max(1, limit // 2)] + [h for h in hits if h["level"] == "federal"])[:limit], key=order):
            shown.append({k: hit[k] for k in ("id", "kind", "title", "buyer", "level", "place", "due", "posted", "set_aside",
                                              "words_matched", "number", "link") if hit[k]} | {"starts": hit["text"][:240]})
            shown[-1].setdefault("due", "No closing date listed. Check that it's still open.")
        return {"results": shown, "lists": covered, "not_searched": elsewhere(state),
                "note": "Only the lists marked searched were searched. Matching words don't make a fit, so read a notice with "
                        "notice_details, then the full documents at its link, before calling it a fit. Deadlines can change."}

    def details(self, id: str) -> dict:
        db = self.open()
        try:
            row = db.execute("SELECT * FROM notices WHERE id = ?", (id,)).fetchone()
        finally:
            db.close()
        if not row:
            raise Problem(f"No notice has the id {id!r}. Ids come from find_rfps.")
        out = {k: row[k] for k in row.keys() if row[k]}
        if row["due"] and row["due"][:10] < self.today().isoformat():
            out["warning"] = f"The deadline has passed ({row['due'][:10]}). Check the link in case it was extended."
        return out | {"next": "The full documents are at the link. Ask the person to download them and drop them into the "
                              "\"Add files here\" folder, then call sync and review_rfp."}


def elsewhere(state: str) -> dict:
    """What this search can't reach, and where to look instead."""
    counties = ("No list covers every county and city. Look on the county's own purchasing page. If you can search the web, "
                "search for the county's name with 'bids' or 'RFP' and use its official site.")
    if not state:
        return {"states": "Give a state code to get its official bid site.", "counties_and_cities": counties}
    name, link = PORTALS[state]
    whole = any(s["state"] == state and s["level"] == "state" for s in OPEN_DATA.values())
    return {"state_site": {"name": name, "link": link,
                           "note": "Its open bids were searched above. The site has the documents." if whole else
                                   "This has to be searched on the site itself. Many need a free vendor account."},
            "counties_and_cities": counties}
