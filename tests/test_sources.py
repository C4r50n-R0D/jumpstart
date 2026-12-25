"""Connections, grants, budgets and social media, against simulated services."""

import json
import stat
from base64 import urlsafe_b64encode
from datetime import date, datetime, timezone
from email.message import EmailMessage

import pytest
import requests
from mcp import Client

from jumpstart import connect, grants
from jumpstart.server import build
from jumpstart.work import Problem
from test_jumpstart import Caller, anyio_backend, call, workspace  # noqa: F401

pytestmark = pytest.mark.anyio


class Reply:
    def __init__(self, data=None, status=200, content=b"", headers=None):
        self.data, self.status_code, self.content, self.headers = data, status, content, headers or {}

    def json(self):
        if self.data is None:
            raise ValueError
        return self.data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))


class Service:
    """Answers each address from a table; a list gives successive answers."""

    def __init__(self, table):
        self.table, self.headers, self.asked = table, {}, []

    def get(self, url, params=None, timeout=None):
        self.asked.append((url, params or {}))
        answer = self.table[url]
        if callable(answer):
            answer = answer(params or {})
        if isinstance(answer, list):
            answer = answer.pop(0)
        return answer if isinstance(answer, Reply) else Reply(answer)


@pytest.fixture(autouse=True)
def quick_and_private(monkeypatch, tmp_path):
    monkeypatch.setattr(connect.time, "sleep", lambda s: None)
    monkeypatch.setenv("JUMPSTART_SECRETS", str(tmp_path / "secrets"))


S = "https://slack.com/api/"


def slack_service(now, **changes):
    table = {
        S + "conversations.list": lambda p: (
            {"ok": True, "channels": [{"id": "C2", "name": "team"}], "response_metadata": {"next_cursor": ""}}
            if p.get("cursor") else
            {"ok": True, "channels": [{"id": "C1", "name": "other"}], "response_metadata": {"next_cursor": "n"}}),
        S + "users.list": {"ok": True, "members": [
            {"id": "U1", "name": "dana", "profile": {"real_name": "Dana Whitfield", "email": "dana@riverbendpantry.example"}}]},
        S + "conversations.history": [Reply({}, 429, headers={"Retry-After": "1"}), Reply({"ok": True, "messages": [
            {"type": "message", "user": "U1", "text": "Invoice &amp; receipt for <https://x.example|the truck>", "ts": f"{now}.000100",
             "thread_ts": f"{now}.000100", "reply_count": 1}]})],
        S + "conversations.replies": {"ok": True, "messages": [
            {"type": "message", "user": "U1", "text": "parent", "ts": f"{now}.000100", "thread_ts": f"{now}.000100"},
            {"type": "message", "user": "U1", "text": "Paid it", "ts": f"{now + 5}.000100", "thread_ts": f"{now}.000100"}]},
    }
    return Service({**table, **{S + k: v for k, v in changes.items()}})


async def test_slack_pull_pages_retries_and_reaches_the_graph(workspace):
    connect.save_secret(workspace, "slack", {"token": "xoxb-1"})
    now = int(datetime.now(timezone.utc).timestamp()) - 100
    service = slack_service(now)
    result = connect.Slack(workspace, service).pull({"channels": ["team", "gone"], "days": 30})
    assert result["messages"] == 2 and "#gone wasn't found" in result["warnings"][0]
    assert service.headers["Authorization"] == "Bearer xoxb-1"
    async with Client(build(workspace)) as client:
        call = Caller(client)
        await call("sync")
        hit = (await call("search", query="paid it"))["results"][0]
        assert hit["name"] == "#team: Paid it" and hit["sender"] == "dana@riverbendpantry.example"


def test_slack_failure_keeps_the_last_copy(workspace):
    connect.save_secret(workspace, "slack", {"token": "xoxb-1"})
    before = sorted(p.name for p in (workspace / "slack").rglob("*"))
    service = slack_service(1, **{"conversations.history": {"ok": False, "error": "not_in_channel"}})
    with pytest.raises(connect.ConnectionProblem, match="/invite"):
        connect.Slack(workspace, service).pull({"channels": ["team"]})
    assert sorted(p.name for p in (workspace / "slack").rglob("*")) == before


def google_service(mail_ids=("m1",), files=None):
    mail = EmailMessage()
    mail["From"], mail["To"] = "Zoe Park <zoe@citybank.example>", "dana@riverbendpantry.example"
    mail["Date"], mail["Subject"], mail["Message-ID"] = "Mon, 21 Dec 2026 09:00:00 +0000", "Loan papers", "<z1@x>"
    mail.set_content("The loan papers are attached.")
    mail.add_attachment(b"SECRETPDF", maintype="application", subtype="pdf", filename="loan.pdf")
    raw = urlsafe_b64encode(mail.as_bytes()).decode().rstrip("=")
    files = [{"id": "d1", "name": "../Impact: notes", "mimeType": "application/vnd.google-apps.document",
              "modifiedTime": "2026-12-01T10:00:00.000Z"},
             {"id": "s1", "name": "Numbers", "mimeType": "application/vnd.google-apps.spreadsheet",
              "modifiedTime": "2026-12-01T10:00:00.000Z"}] if files is None else files
    return Service({
        connect.GMAIL + "/labels": {"labels": [{"id": "L1", "name": "Work"}]},
        connect.GMAIL + "/messages": {"messages": [{"id": i} for i in mail_ids]},
        connect.GMAIL + "/messages/m1": {"raw": raw},
        connect.CALENDAR + "/primary/events": {"items": [
            {"id": "e1", "summary": "Loan call, part 1", "start": {"dateTime": "2027-01-07T15:00:00-05:00"},
             "end": {"dateTime": "2027-01-07T15:30:00-05:00"},
             "attendees": [{"email": "zoe@citybank.example", "displayName": "Zoe Park"}]},
            {"id": "e2", "summary": "Closed", "start": {"date": "2027-01-08"}, "end": {"date": "2027-01-09"}},
            {"id": "e3", "status": "cancelled"}]},
        connect.DRIVE: {"files": files},
        connect.DRIVE + "/d1/export": Reply(content=b"# Impact notes\n\nThe tutoring pilot reached 77 students."),
    })


CHOSEN = {"mail_labels": ["work"], "calendars": ["primary"], "drive_folders": ["F1"], "days": 30}


async def test_google_pull_reaches_the_graph_without_attachments(workspace):
    service = google_service()
    result = connect.Google(workspace, service).pull(CHOSEN)
    assert (result["mail"], result["events"], result["documents"]) == (1, 2, 1)
    assert result["warnings"] == ["Skipped Numbers in Drive: this file type isn't supported yet."]
    saved = (workspace / "inbox" / "google" / "m1.eml").read_text()
    assert "loan papers" in saved and "SECRETPDF" not in saved and "pdf" not in saved.lower()
    assert [p.name for p in (workspace / "documents" / "google-drive").rglob("*.md")] == ["_Impact_ notes.md"]
    async with Client(build(workspace)) as client:
        call = Caller(client)
        await call("sync")
        links = (await call("about", name="Zoe Park"))["links"]
        assert links["sent"][0]["name"] == "Loan papers"
        assert links["attends"][0]["date"] == "2027-01-07T15:00-05:00"
        assert (await call("search", query="tutoring students"))["results"][0]["name"] == "Impact notes"


def test_google_pull_drops_what_left_the_label_and_does_not_refetch(workspace):
    connect.Google(workspace, google_service()).pull(CHOSEN)
    again = google_service()
    connect.Google(workspace, again).pull(CHOSEN)
    fetched = [url for url, _ in again.asked]
    assert connect.GMAIL + "/messages/m1" not in fetched and connect.DRIVE + "/d1/export" not in fetched
    connect.Google(workspace, google_service(mail_ids=(), files=[])).pull(CHOSEN)
    assert not list((workspace / "inbox" / "google").iterdir())
    assert not list((workspace / "documents" / "google-drive").iterdir())
    assert (workspace / "documents" / "food-safety-plan.md").exists()


def test_google_failure_in_one_source_keeps_the_others(workspace):
    service = google_service()
    service.table[connect.GMAIL + "/labels"] = Reply({"error": {"message": "Gmail API is off"}}, 403)
    result = connect.Google(workspace, service).pull(CHOSEN)
    assert "Gmail API is off" in result["warnings"][0] and result["events"] == 2


def test_only_needed_google_permissions_are_requested():
    assert connect.google_scopes({"calendars": ["primary"], "mail_labels": []}) == [
        "https://www.googleapis.com/auth/calendar.readonly"]
    assert all(s.endswith(".readonly") for s in connect.SCOPES.values())


def test_token_is_private_outside_the_workspace_and_removed(workspace):
    connect.save_secret(workspace, "slack", {"token": "xoxb-1"})
    connect.save_settings(workspace, "slack", {"channels": ["team"]})
    file = connect.secret_file(workspace, "slack")
    assert stat.S_IMODE(file.stat().st_mode) == 0o600 and not file.is_relative_to(workspace)
    connect.disconnect(workspace, "slack")
    assert not file.exists() and not (workspace / "slack").exists() and connect.settings(workspace) == {}


async def test_sync_warns_when_not_signed_in_and_still_imports(workspace):
    connect.save_settings(workspace, "slack", {"channels": ["team"]})
    async with Client(build(workspace)) as client:
        result = await Caller(client)("sync")
    assert "Not signed in to Slack" in result["warnings"][0] and result["loaded"]["channel"] == 2


async def test_slack_messages_link_to_people_but_channels_are_not_introductions(call):  # noqa: F811
    links = (await call("about", name="#programs"))["links"]
    assert len(links["posted in"]) == 2  # the join notice is left out
    assert "@Dana Whitfield" in (await call("search", query="truck passed inspection"))["results"][0]["text"]


async def test_grant_call_questions_are_listed(call):  # noqa: F811
    review = await call("review_rfp", document="Hollis Family Foundation: Healthy Food Access Grant 2027")
    questions = [r["requirement"] for r in review["requirements"] if r["kind"] == "question"]
    assert len(questions) == 5
    assert any("Indirect costs may not exceed" in r["requirement"] for r in review["requirements"])


def test_find_grants_sends_only_search_terms_and_reads_hits():
    sent = {}

    def post(url, json, timeout):
        sent.update(url=url, body=json)
        return Reply({"errorcode": 0, "data": {"hitCount": 5, "oppHits": [
            {"id": "362731", "number": "X-1", "title": "Food &amp; Farms", "agency": "USDA", "openDate": "12/11/2026",
             "closeDate": "", "oppStatus": "posted"}]}})

    result = grants.find(" food access ", "small business", 5, False, post)
    assert sent["body"] == {"keyword": "food access", "eligibilities": "23|99", "rows": 200, "oppStatuses": "posted"}
    assert result["grants"][0]["title"] == "Food & Farms" and result["grants"][0]["closes"] is None
    assert result["grants"][0]["opens"] == "2026-12-11" and result["matches"] == 5


def test_grant_details_are_plain_text_and_failures_are_explained():
    data = {"errorcode": 0, "data": {"opportunityNumber": "X", "opportunityTitle": "T", "synopsis": {
        "synopsisDesc": "<p>Fresh&nbsp;food</p><b>now</b>", "awardCeiling": "10",
        "applicantTypes": [{"id": "12", "description": "Nonprofits"}]}}}
    found = grants.detail("1", lambda *a, **k: Reply(data))
    assert "<" not in found["summary"] and found["applicants"] == ["Nonprofits"]
    with pytest.raises(Problem, match="could not be reached"):
        grants.detail("1", lambda *a, **k: Reply({}, 503))


async def test_budget_check(call):  # noqa: F811
    found = await call("check_budget", file="hollis-food-access.csv", award_ceiling=60000,
                       indirect_limit_percent=10, match_required_percent=20)
    assert (found["requested"], found["match"]) == (60592.0, 10000.0)
    text = " ".join(found["flags"])
    for part in ("$592.00 over", "Indirect costs are 13.9%", "Match is $10,000.00", "Truck use doesn't show"):
        assert part in text
    assert "No budget called" in await call.error("check_budget", file="../profile.json")


async def test_social_report_compares_periods(call):  # noqa: F811
    found = await call("social_report", start="2026-12-01", end="2026-12-28")
    assert found["total"]["posts"] == 5 and found["previous_period"]["posts"] == 4
    assert found["by_platform"]["Instagram"] == {
        "posts": 2, "engagements": 350, "impressions": 2110, "engagement_rate_percent": 16.59}
    assert found["most_engagements"][0]["topic"] == "volunteers"


async def test_social_reads_platform_exports_and_skips_repeats(call, workspace):  # noqa: F811
    for name in ("facebook-a.csv", "facebook-b.csv"):
        (workspace / "social" / name).write_text(
            "Publish time,Title,Reach,Reactions,Comments,Shares\n01/05/2027 14:30,New truck,\"1,000\",50,5,5\n")
    (workspace / "social" / "odd.csv").write_text("a,b\n1,2\n")
    found = await call("social_report", start="2027-01-01", end="2027-01-31")
    assert found["by_platform"] == {"Facebook": {
        "posts": 1, "engagements": 60, "impressions": 1000, "engagement_rate_percent": 6.0}}
    assert "odd.csv" in found["warnings"][0]


async def test_post_ideas_use_new_facts_and_leave_mail_and_slack_out(call):  # noqa: F811
    found = await call("post_ideas", start="2027-01-04")
    facts = " ".join(f["fact"] for f in found["facts_not_posted_lately"])
    assert "6,210 households" in facts
    assert "3,120 hours" not in facts and "40 cases" not in facts
    assert found["topic_last_used"]["cold storage"] == "2026-11-05"


async def test_planned_posts_reach_the_brief_until_posted(call):  # noqa: F811
    made = await call("plan_post", date="2027-01-06", platform="facebook", text="We served 6,210 households.",
                      source_id="doc:documents/annual-report-2025.md")
    await call("sync")
    due = (await call("weekly_brief", start="2027-01-04"))["due"]
    assert [(d["type"], d["status"]) for d in due] == [("post", "draft")]
    await call("plan_post", date="2027-01-06", platform="facebook", text="We served 6,210 households.",
               status="posted", post_id=made["id"])
    assert (await call("weekly_brief", start="2027-01-04"))["due"] == []


def test_find_grants_puts_title_matches_first_and_drops_stale_forecasts():
    asked = []
    titles = {"both": "Hunger relief", "one": "Food safety", "off": "Tobacco research"}

    def hit(id, status="posted", opens="12/11/2026"):
        return {"id": id, "title": titles.get(id, id), "oppStatus": status, "openDate": opens}

    def post(url, json, timeout):
        asked.append(json["keyword"])
        hits = [hit("both")] if "AND" in json["keyword"] else [hit("old", "forecasted", "03/01/2023"), hit("both"), hit("one"), hit("off")]
        return Reply({"errorcode": 0, "data": {"hitCount": len(hits), "oppHits": hits}})

    found = grants.find("food for the pantry", "small business", 5, True, post, date(2026, 12, 25))
    assert asked == ['"food" AND "pantry"', "food pantry"]
    assert [(g["id"], g["words_matched"]) for g in found["grants"]] == [("one", "any"), ("both", "all")]
    assert (found["matches"], found["old_forecasts_left_out"]) == (1, 1)
    asked.clear()
    grants.find('"food bank" OR pantry', "small business", 5, True, post)
    assert asked == ['"food bank" OR pantry']


async def test_an_email_with_the_same_subject_does_not_hide_the_rfp(call):  # noqa: F811
    for name in ("Community Nutrition Services RFP", "rfps/marlow-community-nutrition-rfp.md", "hollis"):
        assert (await call("review_rfp", document=name))["requirements"]
    assert (await call("check_budget", file="budgets/hollis-food-access.csv"))["requested"] == 60592
    assert (await call("check_budget", file="hollis-grant-budget.csv"))["file"] == "hollis-food-access.csv"
