import csv
import io
from datetime import date

import pytest
import requests

from jumpstart.opportunities import FEDERAL, OPEN_DATA, PORTALS, Index, notice_kind
from jumpstart.work import Problem

TODAY = date(2026, 12, 25)
FIELDS = ["NoticeId", "Title", "Sol#", "Department/Ind.Agency", "Sub-Tier", "PostedDate", "Type", "SetASide", "ResponseDeadLine",
          "PopCity", "PopState", "Link", "Description", "PrimaryContactEmail"]


def notice(id, title, due="2027-01-20T14:00:00-05:00", type="Solicitation", state="", **more):
    row = dict.fromkeys(FIELDS, "") | {"NoticeId": id, "Title": title, "Sol#": f"S-{id}", "Type": type, "ResponseDeadLine": due,
                                       "PopState": state, "PostedDate": "2026-12-01 10:00:00", "Department/Ind.Agency": "USDA",
                                       "Link": f"https://sam.gov/workspace/contract/opp/{id}/view", "PrimaryContactEmail": "a@b.gov"}
    return row | more


NOTICES = [
    notice("1", "Home delivered meals", state="MD", Description="Meals for older adults caf\u00e9.\nTwo lines."),
    notice("2", "Meals study", type="Sources Sought"),
    notice("3", "Meals in Texas", state="TX"),
    notice("4", "Meals already closed", due="2026-12-01T10:00:00-05:00"),
    notice("5", "Meals already awarded", type="Award Notice"),
    notice("6", "Home delivered meals", state="MD", **{"Sol#": "S-1"}),  # an older copy of notice 1
    notice("7", "Meals planned for spring", type="Presolicitation"),
]
LOCAL = {
    "data.montgomerycountymd.gov": [{"number": "11", "description": "Senior meals program", "type": "RFP", "status": "Active",
                                     "closingdate": "2027-01-15T00:00:00.000", "department": "HHS"}],
    "data.lacity.org": [
        {"rampid": "7", "title": "Meals for shelters", "type": None, "department": "Los Angeles County",
         "closedate": "2027-01-08T06:00:00.000", "url": {"url": "https://www.rampla.org/x"}},
        {"rampid": "8", "title": "*CANCELLED* Meals", "closedate": "2027-01-08T06:00:00.000"}],
    "data.sf.gov": [{"event_id": "9", "title": "Meals pool", "due_date": "2100-03-25T13:26:00.000", "category": "Services",
                     "sfcitypartner_link": {"url": "javascript:bad"}}],
    "data.cityofnewyork.us": [{"request_id": "20", "pin": "P1", "short_title": "Meals ideas", "agency_name": "Aging",
                               "selection_method_description": "Request for Information", "due_date": "2027-01-25T17:00:00.000",
                               "additional_description_1": "<p>Tell us &amp; help.</p>"}],
}


class Reply:
    def __init__(self, raw=None, rows=None):
        self.raw, self.rows = raw, rows

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def raise_for_status(self):
        pass

    def json(self):
        return self.rows


class Raw(io.BytesIO):
    decode_content = auto_close = None


@pytest.fixture
def index(tmp_path):
    asked = []

    def get(url, **options):
        asked.append((url, options))
        if url == FEDERAL:
            out = io.StringIO(newline="")
            writer = csv.DictWriter(out, FIELDS)
            writer.writeheader()
            writer.writerows(NOTICES)
            return Reply(Raw(out.getvalue().encode("cp1252")))
        site = url.split("/")[2]
        if site not in LOCAL:
            raise requests.ConnectionError("down")
        return Reply(rows=LOCAL[site])

    index = Index(tmp_path / "o.db", get, TODAY)
    index.asked = asked
    return index


def test_searches_federal_and_county_lists_without_sending_the_words(index):
    found = index.search("meals", "md", False, 10)
    assert {r["title"] for r in found["results"]} == {"Home delivered meals", "Senior meals program", "Meals study",
                                                      "Meals planned for spring"}
    kinds = {r["title"]: r["kind"] for r in found["results"]}
    assert kinds["Meals study"] == "RFI" and kinds["Senior meals program"] == "RFP"
    assert kinds["Meals planned for spring"] == "coming soon"
    assert [x["searched"] for x in found["lists"]] == [True, True]
    assert "emma.maryland.gov" in found["not_searched"]["state_site"]["link"]
    assert "meals" not in str(index.asked).lower()
    index.search("meals", "MD", False, 10)
    assert len(index.asked) == 2  # today's copies are used again


def test_says_which_lists_failed_and_still_answers(index):
    found = index.search("meals", "", False, 40)
    lists = {x["source"]: x for x in found["lists"]}
    assert not lists["Delaware"]["searched"] and "ConnectionError" in lists["Delaware"]["why"]
    assert lists["New York City"]["matches"] == 1
    by = {r["title"]: r for r in found["results"]}
    assert "*CANCELLED* Meals" not in by
    assert by["Meals for shelters"]["due"] == "2027-01-07T22:00"  # the list gives UTC
    assert "still open" in by["Meals pool"]["due"] and "link" not in by["Meals pool"]
    assert by["Meals ideas"]["kind"] == "RFI" and by["Meals ideas"]["link"].endswith("/RequestDetail/20")
    assert by["Meals ideas"]["starts"] == "Tell us & help."


def test_rfis_only_details_and_bad_input(index):
    found = index.search("meals", "NY", True, 10)
    assert {r["kind"] for r in found["results"]} == {"RFI"}
    details = index.details("federal:1")
    assert "caf\u00e9" in details["text"] and "a@b.gov" not in str(details)
    for bad in (lambda: index.search("meals", "Maryland", False, 5), lambda: index.search("the", "", False, 5),
                lambda: index.details("nope")):
        with pytest.raises(Problem):
            bad()


def test_a_slow_download_says_so(index):
    import threading
    gate, get = threading.Event(), index.get
    index.get = lambda url, **o: (gate.wait(5), get(url, **o))[1]
    index.wait = 0.05
    found = index.search("meals", "TX", False, 5)
    assert "Still downloading" in found["lists"][0]["why"] and not found["results"]
    gate.set()
    index.wait = 10
    assert index.search("meals", "TX", False, 5)["results"][0]["title"] == "Meals in Texas"


def test_every_state_has_a_link_and_sources_are_complete():
    assert len(PORTALS) == 51 and all(link.startswith("https://") for _, link in PORTALS.values())
    assert all({"level", "state", "site", "id", "due", "title", "number", "buyer"} <= s.keys() for s in OPEN_DATA.values())


@pytest.mark.parametrize("said, kind", [("RFB - Request For Bid", "bid"), ("Request for Proposals", "RFP"), ("Sources Sought", "RFI"),
                                        ("RFQ - Request for Quote", "RFQ"), ("Personal Services", "solicitation")])
def test_names_the_kind(said, kind):
    assert notice_kind(said) == kind
