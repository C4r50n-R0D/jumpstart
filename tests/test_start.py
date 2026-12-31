"""Setting up from a chat, with no terminal."""

import json
import zipfile
from pathlib import Path

import pytest
from mcp import Client
from test_jumpstart import Caller, anyio_backend  # noqa: F401

from jumpstart import connect, start
from jumpstart.server import build, workspace_from

ROOT = Path(__file__).parent.parent
pytestmark = pytest.mark.anyio


@pytest.fixture
def home(tmp_path):
    return tmp_path / "MyJumpStart"


@pytest.fixture
async def call(home):
    async with Client(build(home)) as client:
        yield Caller(client)


async def test_new_person_sets_up_and_asks_a_question(call, home):
    assert (await call("status"))["setup_needed"]
    assert "Set up the organization first" in await call.error("sync")
    made = await call("set_up", name="Elm Street Clinic", domain="@Elm.example", timezone="America/Chicago")
    assert made["profile"]["domain"] == "elm.example"
    drop = Path(made["add_files_in"])
    (drop / "Annual report.md").write_text("# Annual report\n\nWe held 412 dental visits in 2026.")
    (drop / "City_RFP_2027.txt").write_text("Proposals must include a budget.")
    (drop / "people.csv").write_text("Name,Email,Organization,Role\nAna Ruiz,ana@elm.example,Elm Street Clinic,Director\n")
    (drop / "photo.heic").write_bytes(b"x")
    result = await call("sync")
    assert result["sorted"] == {"Annual report.md": "documents/Annual report.md", "City_RFP_2027.txt": "rfps/City_RFP_2027.txt",
                                "people.csv": "contacts.csv"}
    assert "photo.heic is still in" in result["warnings"][0] and (drop / "photo.heic").exists()
    assert "412 dental" in json.dumps(await call("search", query="dental visits"))


async def test_wrong_details_leave_no_broken_profile(call, home):
    await call.error("set_up", name="Elm", timezone="Chicago")
    assert not (home / "profile.json").exists()
    await call("set_up", name="Elm", timezone="America/Chicago")
    await call.error("set_up", name="Elm", timezone="Chicago")
    assert json.loads((home / "profile.json").read_text())["timezone"] == "America/Chicago"


async def test_sample_stays_apart_from_real_records(call, home):
    result = await call("use_sample", on=True)
    assert result["loaded"]["person"] > 3 and (await call("status"))["sample"]
    assert not (home / "contacts.csv").exists()
    await call("set_up", name="Elm")
    status = await call("status")
    assert not status["sample"] and "contacts.csv" in status["missing"]
    await call("sync")
    assert "No match" in str(await call.client.call_tool("about", {"name": "Dana Whitfield"})) or \
        (await call.client.call_tool("about", {"name": "Dana Whitfield"})).is_error


def test_dropped_files_never_replace_what_is_there(tmp_path):
    for folder in ("documents", start.DROP):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "plan.md").write_text(folder)
    (tmp_path / "contacts.csv").write_text("name,email\n")
    (tmp_path / start.DROP / "new.csv").write_text("name,email\nA,a@b.example\n")
    moved, warnings = start.sort_dropped(tmp_path)
    assert moved == {"plan.md": "documents/plan 2.md"} and (tmp_path / "documents" / "plan.md").read_text() == "documents"
    assert "already a contacts.csv" in warnings[0]


def test_zips_give_only_mail_calendars_and_slack_inside_the_workspace(tmp_path):
    drop = tmp_path / start.DROP
    drop.mkdir()
    with zipfile.ZipFile(drop / "takeout.zip", "w") as z:
        z.writestr("Takeout/Mail/Work.mbox", "")
        z.writestr("../../escape.ics", "")
        z.writestr("Takeout/Photos/a.jpg", "")
    with zipfile.ZipFile(drop / "team.zip", "w") as z:
        z.writestr("users.json", "[]")
        z.writestr("general/2026-12-01.json", "[]")
        z.writestr("../evil.json", "[]")
        z.writestr("../out/evil.json", "[]")
    with zipfile.ZipFile(drop / "other.zip", "w") as z:
        z.writestr("a.jpg", "")
    moved, warnings = start.sort_dropped(tmp_path)
    found = {p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file()}
    assert found == {"inbox/takeout Work.mbox", "calendar/takeout escape.ics", "slack/users.json",
                     "slack/general/2026-12-01.json", f"{start.DROP}/other.zip"}
    assert len(moved) == 2 and len(warnings) == 1


def test_installer_settings_can_be_blank(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    for blank in ("", "${user_config.folder}"):
        monkeypatch.setenv("JUMPSTART_WORKSPACE", blank)
        assert workspace_from(None) == tmp_path / "MyJumpStart"
    documents = tmp_path / "Documents"
    documents.mkdir()
    monkeypatch.setenv("JUMPSTART_WORKSPACE", str(documents))
    assert workspace_from(None) == documents.resolve()
    (documents / start.DROP).mkdir()
    assert workspace_from(None) == documents.resolve()
    (documents / "taxes.pdf").touch()
    assert workspace_from(None) == documents.resolve() / "MyJumpStart"


async def test_slack_connects_with_the_token_from_settings(call, monkeypatch):
    await call("set_up", name="Elm")
    assert "not in chat" in await call.error("connect_slack", channels=["team"])
    monkeypatch.setenv("JUMPSTART_SLACK_TOKEN", "xoxb-from-settings")
    monkeypatch.setattr(connect.Slack, "call", lambda self, method, **_: {"ok": True, "team": "Elm"})
    await call("connect_slack", channels=["#team"])
    assert (await call("status"))["connections"]["slack"]["channels"] == ["team"]


async def test_google_accepts_folder_links_and_needs_a_client_file(call, home, tmp_path, monkeypatch):
    await call("set_up", name="Elm")
    assert "Choose at least one" in await call.error("connect_google")
    link = "https://drive.google.com/drive/folders/1AbC_d-9?usp=sharing"
    assert "no Google client file" in await call.error("connect_google", drive_folders=[link])
    (tmp_path / "client.json").write_text("{}")
    monkeypatch.setenv("JUMPSTART_GOOGLE_CLIENT", str(tmp_path / "client.json"))
    assert "isn't a Google client file" in await call.error("connect_google", drive_folders=[link])
    monkeypatch.setattr(connect, "google_sign_in", lambda *_: None)
    await call("connect_google", drive_folders=[link])
    assert connect.settings(home)["google"]["drive_folders"] == ["1AbC_d-9"]


async def test_every_guide_can_be_read_and_the_installer_lists_every_tool(call):
    tools = {t.name: t for t in (await call.client.list_tools()).tools}
    jobs = tools["guide"].input_schema["properties"]["job"]["enum"]
    assert {p.parent.name for p in (ROOT / "skills").glob("*/SKILL.md")} == set(jobs) - {"30-day-plan"}
    for job in jobs:
        assert len((await call("guide", job=job))["steps"]) > 300
    manifest = json.loads((ROOT / "manifest.json").read_text())
    assert {t["name"] for t in manifest["tools"]} == set(tools)
    plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text())
    assert manifest["version"] == plugin["version"] and f'version = "{plugin["version"]}"' in (ROOT / "pyproject.toml").read_text()


async def test_people_can_ask_what_it_does(call):
    manifest = json.loads((ROOT / "manifest.json").read_text())
    offered = {p.name for p in (await call.client.list_prompts()).prompts}
    assert offered == {p["name"] for p in manifest["prompts"]}
    for prompt in manifest["prompts"]:
        assert (await call.client.get_prompt(prompt["name"])).messages[0].content.text == prompt["text"]
    assert "Gmail" in (await call("guide", job="capabilities"))["steps"]


async def test_every_tool_has_a_title_and_says_what_it_may_change(call):
    for tool in (await call.client.list_tools()).tools:
        notes = tool.annotations
        assert notes.title and None not in (notes.read_only_hint, notes.destructive_hint, notes.open_world_hint), tool.name


def test_the_plugin_starts_with_no_settings_filled_in():
    """Cowork skips a server whose settings have no default, and the directory refuses uv without a locked install."""
    plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text())
    assert all("default" in option for option in plugin["userConfig"].values())
    assert "--locked" in plugin["mcpServers"]["jumpstart"]["args"]


async def test_open_folder_makes_and_opens_it(call, home, monkeypatch):
    opened = []
    monkeypatch.setattr(start.sys, "platform", "darwin")
    monkeypatch.setattr(start.subprocess, "Popen", lambda args, **_: opened.append(args))
    await call("open_folder")
    assert opened == [["open", str(home / start.DROP)]] and (home / start.DROP).is_dir()

