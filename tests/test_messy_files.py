"""Files as people really have them: saved by Excel, exported by Google or Outlook, named anything."""

import json
from datetime import date

import pytest
from mcp import Client
from test_jumpstart import Caller, anyio_backend, call, workspace  # noqa: F401

from jumpstart.ingest import read_day, read_rows
from jumpstart.server import build
from jumpstart.start import DROP
from jumpstart.calls import dates_in

pytestmark = pytest.mark.anyio


@pytest.fixture
async def shop(tmp_path):
    async with Client(build(tmp_path / "w")) as client:
        caller = Caller(client)
        await caller("set_up", name="Elm Shop", domain="elm.example", timezone="America/Chicago")
        caller.home = tmp_path / "w"
        yield caller


async def test_contacts_saved_by_excel_keep_their_accents(shop):
    (shop.home / DROP / "people.csv").write_bytes("Name,Email,Organization\r\nJosé Peña,jose@city.example,City\r\n".encode("cp1252"))
    assert (await shop("sync"))["warnings"] == []
    assert (await shop("about", name="José Peña"))["thing"]["email"] == "jose@city.example"


@pytest.mark.parametrize("head", ["First Name,Last Name,E-mail 1 - Value,Organization Name,Organization Title",
                                  "First Name,Last Name,E-mail Address,Company,Job Title"])
async def test_google_and_outlook_contact_exports(shop, head):
    (shop.home / DROP / "contacts export.csv").write_text(f"{head}\nAna,Ruiz,ana@city.example,City of Elm,Buyer\n")
    assert (await shop("sync"))["sorted"] == {"contacts export.csv": "contacts.csv"}
    thing = (await shop("about", name="Ana Ruiz"))["thing"]
    assert (thing["email"], thing["role"]) == ("ana@city.example", "Buyer")


def test_utf16_and_blank_rows(tmp_path):
    (tmp_path / "a.csv").write_bytes("Name,Hours\r\nZoë,8\r\n,\r\n".encode("utf-16"))
    assert read_rows(tmp_path / "a.csv") == [{"name": "Zoë", "hours": "8"}]


async def test_timesheets_saved_by_excel(shop):
    (shop.home / "payroll" / "staff.csv").write_text("name,type,expected_hours\nBen Cole,hourly,16\n")
    (shop.home / "payroll" / "timesheets.csv").write_text(
        "name,date,hours\nBen Cole,1/4/2027,8\nben cole ,01/05/27,8\nBen Cole,1/6/2027,eight\n")
    result = await shop("payroll_check", period_start="2027-01-04", period_end="2027-01-10")
    assert result["people"] == [{"name": "Ben Cole", "type": "hourly", "hours": 16}]
    assert result["flags"] == ["Line 4 of timesheets.csv has a date or hours that can't be read."]


async def test_a_call_is_recognized_by_what_it_says(shop):
    drop = shop.home / DROP
    (drop / "bike classes.txt").write_text("City of Elm\n\nRequest for Proposals: Bike classes\n\nProposals are due 15 January 2027.")
    (drop / "our bid.txt").write_text("Proposal submitted to the City in response to its Request for Proposals.")
    assert (await shop("sync"))["sorted"] == {"bike classes.txt": "rfps/bike classes.txt", "our bid.txt": "documents/our bid.txt"}


async def test_brief_shows_rfp_dates_until_the_rfp_is_declined(call):
    found = (await call("weekly_brief", start="2027-01-04"))["dates_in_rfps"]
    assert [(d["date"], d["text"]) for d in found] == [("2027-01-08", "Questions are due January 8, 2027.")]
    await call("track_opportunity", name="County", due="2027-01-22", status="declined", document=found[0]["id"])
    assert (await call("weekly_brief", start="2027-01-04"))["dates_in_rfps"] == []


async def test_a_budget_can_be_named_loosely(call):
    result = await call("check_budget", file="hollis")
    assert result["file"] == "hollis-food-access.csv"
    assert "No budget called" in await call.error("check_budget", file="../profile")


def test_more_ways_to_write_a_date():
    text = "Due Jan. 15, 2027. Talks on 3 Sept 2027. Awards March 1st, 2027. Ends 31 May 2027."
    assert [d["date"] for d in dates_in(text)] == ["2027-01-15", "2027-03-01", "2027-05-31", "2027-09-03"]
    assert read_day("1/4/2027") == read_day("01/04/27") == date(2027, 1, 4)
    assert read_day("soon") is None


async def test_unknown_time_zone_is_explained(shop):
    assert "isn't known" in await shop.error("set_up", name="Elm Shop", timezone="Central")
    assert json.loads((shop.home / "profile.json").read_text())["timezone"] == "America/Chicago"


async def test_a_full_inbox_keeps_the_brief_short(shop):
    mail = "".join(f"From x\nFrom: P <p{i}@city.example>\nTo: a@elm.example\nSubject: Note {i}\n"
                   f"Date: Mon, 4 Jan 2027 {i // 60:02}:{i % 60:02}:00 -0600\nMessage-ID: <{i}@x>\n\nHello\n\n" for i in range(90))
    (shop.home / "inbox" / "a.mbox").write_text(mail)
    await shop("sync")
    brief = await shop("weekly_brief", start="2027-01-05")
    assert (len(brief["waiting_on_us"]), brief["waiting_total"]) == (25, 90)
    assert brief["waiting_on_us"][0]["subject"] == "Note 89"
