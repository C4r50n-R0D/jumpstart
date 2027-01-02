"""The Notion connection, against a simulated Notion."""

import json
from datetime import datetime, timedelta, timezone

import pytest

from jumpstart import connect, notion
from test_jumpstart import anyio_backend, call, workspace  # noqa: F401
from test_notes import found
from test_sources import Reply, quick_and_private  # noqa: F401

pytestmark = pytest.mark.anyio
A, B, C = ("a" * 32, "b" * 32, "c" * 32)


def dashed(id):
    return f"{id[:8]}-{id[8:12]}-{id[12:16]}-{id[16:20]}-{id[20:]}"


class FakeNotion:
    """Two pages to a list, like a service with many."""

    def __init__(self):
        self.pages, self.headers, self.asked, self.down, self.hidden = {}, {}, [], None, set()

    def write(self, id, title, text, edited="2026-12-01T10:00:00.000Z", **properties):
        self.pages[id] = ({"object": "page", "id": dashed(id), "last_edited_time": edited, "url": f"https://www.notion.so/{id}",
                           "properties": {"Name": {"type": "title", "title": [{"plain_text": title}]}, **properties}}, text)

    def get(self, url, params=None, timeout=None):
        self.asked.append(url.removeprefix(notion.API))
        if self.down:
            return Reply({"message": "no"}, status=self.down)
        if url.endswith("/users/me"):
            return Reply({"bot": {"workspace_name": "Riverbend HQ"}})
        id = url.split("/pages/")[1].split("/")[0]
        if id not in self.pages:
            return Reply({}, status=404)
        page, text = self.pages[id]
        return Reply({"markdown": text, "truncated": False} if url.endswith("/markdown") else page)

    def post(self, url, json=None, timeout=None):
        assert url == notion.API + "/search"
        self.asked.append("/search")
        if self.down:
            return Reply({"message": "no"}, status=self.down)
        pages = sorted((p for i, (p, _) in self.pages.items() if i not in self.hidden), key=lambda p: p["last_edited_time"], reverse=True)
        at = int(json.get("start_cursor", 0))
        return Reply({"results": pages[at:at + 2], "has_more": at + 2 < len(pages), "next_cursor": str(at + 2)})


@pytest.fixture
def service(monkeypatch):
    fake = FakeNotion()
    fake.write(A, "Q1/Q2 plan", 'The zeppelin route. <mention-user url="user://1">Helen Marsh</mention-user> owns it. '
               f'<page url="https://www.notion.so/Budget-{B}">Budget</page> {{color="blue"}}\n![Map](https://files.example/key?sig=xylophone)\n'
               '<table><tr><td>eggs</td><td>12</td></tr></table>',
               "2026-12-03T10:00:00.000Z", Status={"type": "status", "status": {"name": "Active"}},
               Date={"type": "date", "date": {"start": "2026-12-02", "end": None}},
               Client={"type": "relation", "relation": [{"id": dashed(C)}]}, Done={"type": "checkbox", "checkbox": False})
    fake.write(B, "Budget", "Pallets cost more.")
    fake.write(C, "Client", "A kazoo donor.", "2026-12-02T10:00:00.000Z")
    monkeypatch.setattr(notion.requests, "Session", lambda: fake)
    monkeypatch.setenv("JUMPSTART_NOTION_TOKEN", "made-up")
    return fake


def wait(workspace):
    """As if the last check was a while ago."""
    file = workspace / notion.FOLDER / notion.INDEX
    index = json.loads(file.read_text())
    index["checked"] = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    file.write_text(json.dumps(index))


async def test_shared_pages_reach_the_graph_with_their_links_and_columns(call, workspace, service):  # noqa: F811
    result = await call("connect_notion")
    assert result["workspace"] == "Riverbend HQ" and result["last_edited_pages"][0] == "Q1/Q2 plan"
    assert "Call sync" in (await call("search", query="zeppelin"))["warnings"][0]
    synced = await call("sync")
    assert synced["warnings"] == [] and synced["pulled"]["notion"] == {"pages": 3, "left": 0}
    hit = (await call("search", query="zeppelin"))["results"][0]
    assert (hit["name"], hit["source"], hit["url"], hit["date"]) == ("Q1/Q2 plan", "Notion: Q1/Q2 plan", f"https://www.notion.so/{A}", "2026-12-02")
    assert {(x["link"], x["name"]) for x in hit["linked"]} == {("mentions", "Helen Marsh"), ("links to", "Budget"), ("links to", "Client")}
    text = (await call("about", name="Q1/Q2 plan"))["thing"]["text"]
    assert "Status: Active" in text and "eggs | 12" in text and "Map" in text
    assert not any(bit in text for bit in ("sig=", "<", "color", "Done"))
    assert service.headers["Authorization"] == "Bearer made-up" and "made-up" not in (workspace / "connections.json").read_text()


async def test_edits_are_found_by_a_lookup_without_fetching_everything(call, workspace, service):  # noqa: F811
    await call("connect_notion")
    await call("sync")
    service.asked.clear()
    assert found(await call("search", query="kazoo")) == ["Client"]
    assert service.asked == []  # checked moments ago
    service.write(C, "Client renamed", "A trombone donor.", "2026-12-04T10:00:00.000Z")
    wait(workspace)
    assert found(await call("search", query="kazoo")) == []
    assert found(await call("search", query="trombone")) == ["Client renamed"]
    assert service.asked == ["/search", f"/pages/{C}/markdown"]
    assert len(list((workspace / notion.FOLDER).glob("*.md"))) == 3


async def test_a_page_edited_this_minute_is_fetched_again(call, workspace, service):  # noqa: F811
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:00.000Z")
    service.write(C, "Client", "first", now)
    await call("connect_notion")
    await call("sync")
    service.write(C, "Client", "bassoon", now)
    wait(workspace)
    assert found(await call("search", query="bassoon")) == ["Client"]


async def test_unshared_pages_go_but_a_page_search_missed_stays(call, workspace, service):  # noqa: F811
    await call("connect_notion")
    await call("sync")
    service.hidden.add(B)
    del service.pages[C]
    await call("sync")
    assert found(await call("search", query="kazoo")) == []
    assert found(await call("search", query="pallets")) == ["Budget"]


async def test_an_outage_keeps_the_copies_and_says_so(call, workspace, service):  # noqa: F811
    await call("connect_notion")
    await call("sync")
    service.down = 503
    wait(workspace)
    for _ in range(2):  # the second doesn't ask again, but still says so
        result = await call("search", query="zeppelin")
        assert found(result) == ["Q1/Q2 plan"] and "couldn't be checked" in result["warnings"][0]
    assert service.asked.count("/search") == 2 + 2 + 1  # two lists each to connect and to sync, then one lookup
    assert "last copy was used" in (await call("sync"))["warnings"][0]
    service.down = None
    assert (await call("sync"))["warnings"] == [] and "warnings" not in await call("search", query="zeppelin")


async def test_a_long_first_copy_continues_with_the_next_sync(call, service, monkeypatch):  # noqa: F811
    await call("connect_notion")
    monkeypatch.setattr(notion, "LONGEST", -1)
    assert "3 Notion pages are still to be copied" in (await call("sync"))["warnings"][0]
    monkeypatch.setattr(notion, "LONGEST", 100)
    assert (await call("sync"))["pulled"]["notion"]["pages"] == 3


async def test_the_connection_wins_over_an_older_export_and_disconnecting_deletes_its_copies(call, workspace, service):  # noqa: F811
    export = workspace / "notes" / "Export" / f"Budget {B}.md"
    export.parent.mkdir(parents=True)
    export.write_text("oboe")
    await call("connect_notion")
    await call("sync")
    assert found(await call("search", query="oboe")) == []
    await call("disconnect", source="notion")
    assert not (workspace / notion.FOLDER).exists() and export.exists()
    assert found(await call("search", query="pallets kazoo", types=["note"])) == []


async def test_connecting_explains_what_is_missing(call, workspace, service, monkeypatch):  # noqa: F811
    service.down = 401
    assert "token isn't valid" in await call.error("connect_notion")
    service.down, service.pages = None, {}
    assert "Content access" in await call.error("connect_notion")
    monkeypatch.delenv("JUMPSTART_NOTION_TOKEN")
    assert "not in chat" in await call.error("connect_notion")
    assert "notion" not in connect.settings(workspace)


async def test_one_page_that_fails_does_not_stop_the_rest_and_a_cut_short_lookup_catches_up(call, workspace, service, monkeypatch):  # noqa: F811
    await call("connect_notion")
    await call("sync")
    for number, id in enumerate((A, B, C)):
        service.write(id, f"Page {number}", f"oboe{number}", f"2026-12-05T1{number}:00:00.000Z")
    times = iter([0, 0, 0, 99, 0, 0, 0, 0, 0, 0])  # the lookup runs out of time after copying one page
    monkeypatch.setattr(notion, "clock", lambda: next(times))
    wait(workspace)
    assert found(await call("search", query="oboe2 oboe1 oboe0")) != []
    wait(workspace)
    assert sorted(found(await call("search", query="oboe2 oboe1 oboe0"))) == ["Page 0", "Page 1", "Page 2"]
    monkeypatch.setattr(notion, "clock", lambda: 0)
    get = service.get
    service.write(C, "Broken", "x", "2026-12-07T10:00:00.000Z")
    service.write(B, "Fine", "tuba", "2026-12-06T10:00:00.000Z")
    service.get = lambda url, **k: Reply({"message": "odd page"}, status=400) if url.endswith(f"{C}/markdown") else get(url, **k)
    assert "odd page" in (await call("sync"))["warnings"][0]
    assert found(await call("search", query="tuba")) == ["Fine"]


def test_code_keeps_its_tags_and_layout_goes():
    text = '<callout icon="x">\n\tNote\n</callout>\n```html\n<table>\n```\n# Plan {toggle="true" color="red"}\n<mention-date start="2027-01-05" end="2027-01-06"/> 2 < 3'
    assert notion.readable(text) == "Note\n\n```html\n<table>\n```\n# Plan\n2027-01-05 to 2027-01-06 2 < 3"


async def test_a_page_notion_cannot_send_is_named_and_the_older_ones_still_arrive(call, workspace, service, monkeypatch):  # noqa: F811
    get = service.get
    service.get = lambda url, **k: Reply({"message": "oops"}, status=500) if url.endswith(f"{A}/markdown") else get(url, **k)
    await call("connect_notion")
    result = await call("sync")
    assert result["pulled"]["notion"]["pages"] == 2 and "Q1/Q2 plan" in result["warnings"][0]
    assert found(await call("search", query="kazoo")) == ["Client"]


async def test_an_outage_partway_stops_instead_of_trying_every_page(call, workspace, service):  # noqa: F811
    for number in range(9):
        service.write(f"{number}" * 32, f"Page {number}", "x")
    get = service.get
    service.get = lambda url, **k: Reply({}, status=503) if url.endswith("/markdown") else get(url, **k)
    await call("connect_notion")
    result = await call("sync")
    assert "last copy was used" in result["warnings"][0] and len(result["warnings"]) == 1


def test_calculated_columns_and_zero_are_kept():
    page = {"properties": {
        "ID": {"type": "unique_id", "unique_id": {"prefix": "BID", "number": 42}},
        "Total": {"type": "rollup", "rollup": {"type": "number", "number": 0, "function": "sum"}},
        "Owners": {"type": "rollup", "rollup": {"type": "array", "function": "show_original", "array": [
            {"type": "people", "people": [{"name": "Helen Marsh"}]}, {"type": "title", "title": [{"plain_text": "Budget"}]}]}},
        "Next": {"type": "rollup", "rollup": {"type": "date", "date": {"start": "2027-01-05", "end": None}, "function": "latest_date"}},
        "Left": {"type": "number", "number": 0}, "Sum": {"type": "formula", "formula": {"type": "number", "number": 0}},
        "Empty": {"type": "rollup", "rollup": {"type": "array", "array": [], "function": "show_original"}}}}
    assert notion.properties(page) == ["ID: BID-42", "Total: 0", "Owners: Helen Marsh, Budget", "Next: 2027-01-05", "Left: 0", "Sum: 0"]


def test_escapes_are_undone_outside_code():
    assert notion.readable(r"\$5,000 \[quoted\] \~2 a\\b `x\$y`" + "\n```\n\\$1\n```") == r"$5,000 [quoted] ~2 a\b `x\$y`" + "\n```\n\\$1\n```"


async def test_a_long_title_in_any_alphabet_fits_a_file_name(call, workspace, service):  # noqa: F811
    service.write(A, "預" * 200, "zither")
    await call("connect_notion")
    assert (await call("sync"))["warnings"] == []
    assert all(len(f.name.encode()) < 255 for f in (workspace / notion.FOLDER).iterdir())
    assert found(await call("search", query="zither")) == ["預" * 200]
