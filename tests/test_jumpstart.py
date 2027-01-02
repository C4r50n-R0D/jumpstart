"""End-to-end checks on the sample nonprofit, mostly through a real MCP client."""

import json
import mailbox
import shutil
import zipfile
from email.message import EmailMessage
from pathlib import Path

import pytest
from mcp import Client

from jumpstart import ingest
from jumpstart.ingest import read_document, split_text
from jumpstart.server import build
from jumpstart.calls import dates_in

SAMPLE = Path(__file__).parent.parent / "sample" / "riverbend"
pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def workspace(tmp_path):
    shutil.copytree(SAMPLE, tmp_path / "w", ignore=shutil.ignore_patterns(".jumpstart"))
    return tmp_path / "w"


class Caller:
    def __init__(self, client):
        self.client = client

    async def __call__(self, tool, **args):
        result = await self.client.call_tool(tool, args)
        assert not result.is_error, result.content[0].text
        return result.structured_content

    async def error(self, tool, **args):
        result = await self.client.call_tool(tool, args)
        assert result.is_error
        return result.content[0].text


@pytest.fixture
async def call(workspace):
    async with Client(build(workspace)) as client:
        caller = Caller(client)
        await caller("sync")
        yield caller


async def test_sync_loads_every_source(call):
    result = await call("sync")
    assert result["warnings"] == []
    assert result["loaded"]["message"] == 18
    assert result["loaded"]["document"] == 8
    assert result["loaded"]["organization"] == 6  # four known, plus the newsletter's and the made-up mail provider


async def test_asking_before_sync_says_what_to_do(tmp_path):
    async with Client(build(tmp_path)) as client:
        assert "Call sync first" in await Caller(client).error("search", query="food")


async def test_only_read_tools_are_marked_read_only(call):
    tools = (await call.client.list_tools()).tools
    writes = {t.name for t in tools if not t.annotations.read_only_hint}
    assert writes == {"sync", "update_support", "plan_post", "track_opportunity", "start_engagement", "set_task_status",
                      "set_up", "use_sample", "open_folder", "connect_slack", "connect_google", "connect_notes", "connect_notion", "disconnect"}


async def test_people_link_to_mail_events_and_employer(call):
    links = (await call("about", name="Helen Marsh"))["links"]
    assert [o["name"] for o in links["works at"]] == ["Marlow County Health Department"]
    assert len(links["sent"]) == 2
    assert [e["name"] for e in links["attends"]] == ["RFP information session"]


async def test_free_mail_address_does_not_become_an_employer(workspace, monkeypatch):
    monkeypatch.setattr(ingest, "FREEMAIL", {"freemail.example"})
    with (workspace / "contacts.csv").open("a") as file:
        file.write("Sam Pell,sam.pell@freemail.example,,Board Treasurer\n")
    async with Client(build(workspace)) as client:
        call = Caller(client)
        await call("sync")
        assert "works at" not in (await call("about", name="Sam Pell"))["links"]


async def test_connection_does_not_run_through_our_own_organization(call):
    result = await call("how_connected", first="Theo Brandt", second="Green Valley Farms")
    assert result["connected"]
    assert "Riverbend Food Pantry" not in [s["name"] for s in result["chain"]]


async def test_search_returns_passage_and_source(call):
    top = (await call("search", query="insurance limit after award"))["results"][0]
    assert top["source"].startswith(("inbox/", "documents/"))
    assert "insur" in top["text"].lower()


async def test_search_survives_query_syntax(call):
    assert "results" in await call("search", query='"OR NEAR( * -food: ^')


async def test_brief_has_meetings_background_and_unanswered_mail(call):
    brief = await call("weekly_brief", start="2027-01-04")
    assert [m["title"] for m in brief["meetings"]] == [
        "Monday team check-in", "Cold storage grant check-in", "RFP information session"]
    names = [b["name"] for b in brief["meetings"][2]["background"]]
    assert "Re: Community Nutrition Services RFP" in names
    assert {w["from"] for w in brief["waiting_on_us"]} == {
        "helen.marsh@marlowcounty.example", "theo@hollisfoundation.example"}


async def test_rfp_review_finds_evidence_and_gaps(call):
    review = await call("review_rfp", document="Community Nutrition Services RFP 2027-04")
    assert "2027-01-22" in [d["date"] for d in review["dates"]]
    assert len([r for r in review["requirements"] if r["kind"] == "required"]) == 10
    by = {r["requirement"]: r for r in review["requirements"]}

    def status(part):
        return next(r["evidence_match"] for text, r in by.items() if part in text)

    assert status("501(c)(3)") == "on topic"
    assert status("report outcomes every quarter") == "on topic"
    assert status("letters of support") == "nothing found"
    assert status("encrypted") == "loosely related"
    assert status("mobile produce market") == "loosely related"
    insurance = next(r for text, r in by.items() if "liability" in text)
    assert "$1,000,000 per occurrence" in insurance["evidence"][0]["passage"]
    sources = {e["id"] for r in review["requirements"] for e in r["evidence"]}
    assert not any(s.startswith("doc:rfps/") for s in sources)  # an RFP is not evidence for itself


async def test_opportunity_and_engagement_survive_sync_and_reach_the_brief(call):
    await call("track_opportunity", name="County nutrition", due="2027-01-08", status="pursuing",
               document="Community Nutrition Services RFP 2027-04")
    made = await call("start_engagement", name="Mobile market 2027", client="Marlow County Health Department",
                      start="2027-01-04", end="2027-06-30",
                      tasks=[{"name": "Kickoff", "due": "2027-01-07", "owner": "Dana Whitfield"},
                             {"name": "First report", "due": "2027-04-15"}])
    await call("sync")
    due = (await call("weekly_brief", start="2027-01-04"))["due"]
    assert [d["name"] for d in due] == ["Kickoff", "County nutrition"]
    done = await call("set_task_status", task_id=made["tasks"][0]["id"], status="done")
    assert done["owner"] == "Dana Whitfield"
    listed = await call("engagements")
    assert listed["engagements"][0]["progress"] == "1 of 2 tasks done"
    assert (await call("about", name="Mobile market 2027"))["links"]["for client"]


async def test_updating_an_opportunity_does_not_duplicate_it(call):
    for status in ("considering", "submitted"):
        await call("track_opportunity", name="Grant A", due="2027-02-01", status=status)
    assert [o["status"] for o in (await call("engagements"))["opportunities"]] == ["submitted"]


async def test_bad_engagement_saves_nothing(call):
    base = dict(name="X", client="Green Valley Farms", start="2027-01-01", end="2027-02-01")
    assert "outside the engagement" in await call.error(
        "start_engagement", **base, tasks=[{"name": "ok", "due": "2027-01-05"}, {"name": "late", "due": "2028-01-01"}])
    assert (await call("engagements"))["engagements"] == []


async def test_payroll_check_flags_problems_and_keeps_payroll_out_of_the_graph(call, workspace):
    result = await call("payroll_check", period_start="2026-12-21", period_end="2027-01-03")
    flags = " ".join(result["flags"])
    assert "Marcus Lee has more than one entry for 2026-12-30" in flags
    assert "Marcus Lee worked 45 hours in the week of 2026-12-21" in flags
    assert "Ines Duarte is hourly and has no timesheet" in flags
    assert "Jo Tran has hours but isn't on the staff list" in flags
    assert "Priya Nair" not in flags
    assert b"Ines Duarte" not in (workspace / ".jumpstart" / "graph.db").read_bytes()


async def test_bad_files_are_reported_and_do_not_stop_the_import(workspace, tmp_path):
    (workspace / "documents" / "broken.pdf").write_bytes(b"not a pdf")
    (workspace / "documents" / "sheet.xlsx").write_bytes(b"x")
    outside = tmp_path / "secret.txt"
    outside.write_text("private")
    (workspace / "documents" / "link.txt").symlink_to(outside)
    async with Client(build(workspace)) as client:
        result = await Caller(client)("sync")
    assert len(result["warnings"]) == 3
    assert result["loaded"]["document"] == 8


async def test_missing_profile_is_explained(tmp_path):
    async with Client(build(tmp_path)) as client:
        assert "No profile.json" in await Caller(client).error("sync")
        assert "Call sync first" in await Caller(client).error("engagements")


async def test_html_mail_and_odd_charset(workspace):
    box = mailbox.mbox(workspace / "inbox" / "more.mbox")
    mail = EmailMessage()
    mail["From"], mail["To"] = "Ana <ana@new-partner.example>", "dana@riverbendpantry.example"
    mail["Date"], mail["Subject"] = "Mon, 21 Dec 2026 09:00:00 +0000", "Résumé of terms"
    mail.set_content("<style>x{}</style><p>Pallet &amp; crate terms</p>", subtype="html")
    mail.replace_header("Content-Type", 'text/html; charset="made-up"')
    box.add(mail)
    box.flush()
    async with Client(build(workspace)) as client:
        call = Caller(client)
        await call("sync")
        hit = (await call("search", query="pallet crate"))["results"][0]
        assert hit["name"] == "Résumé of terms" and "Pallet & crate" in hit["text"]
        assert (await call("about", name="Ana"))["links"]["works at"][0]["name"] == "New Partner"


def test_docx_is_read(tmp_path):
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    with zipfile.ZipFile(tmp_path / "a.docx", "w") as z:
        z.writestr("word/document.xml", f'<w:document xmlns:w="{w}"><w:body><w:p><w:r><w:t>Hello </w:t></w:r>'
                                        "<w:r><w:t>there</w:t></w:r></w:p></w:body></w:document>")
    assert read_document(tmp_path / "a.docx") == "Hello there"


def test_pdf_is_read(tmp_path):
    stream = b"BT /F1 12 Tf 50 700 Td (Audit letter) Tj ET"
    objects = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
               b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
               b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream),
               b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    out, offsets = b"%PDF-1.4\n", []
    for n, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj%s endobj\n" % (n, body)
    xref = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % xref
    (tmp_path / "a.pdf").write_bytes(out)
    assert "Audit letter" in read_document(tmp_path / "a.pdf")


def test_dates_in_common_forms():
    found = dates_in("Due January 22, 2027.\n\nOr 2027-02-01.\n\nOr 3/4/2027.\n\nNever February 31, 2027.")
    assert [d["date"] for d in found] == ["2027-01-22", "2027-02-01", "2027-03-04"]


def test_long_text_is_split_without_loss():
    text = "# Head\n\n" + "word " * 1000
    parts = split_text(text)
    assert sum(p.count("word") for p in parts) == 1000
    assert all(p.startswith("Head") and len(p) < 950 for p in parts)


def test_sample_profile_is_valid_json():
    assert json.loads((SAMPLE / "profile.json").read_text())["name"]
