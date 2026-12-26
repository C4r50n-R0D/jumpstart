"""Support email: what needs an answer, in what order, and what was decided."""

import pytest
from mcp import Client
from test_jumpstart import Caller, anyio_backend, call, workspace  # noqa: F401
from test_sources import Service, google_service

from jumpstart import connect
from jumpstart.server import build
from jumpstart.support import signals

pytestmark = pytest.mark.anyio
HELP, FRIDAY = "help@riverbendpantry.example", "2026-12-11T09:00"


def eml(folder, name, sender, sent, subject, body, extra="", to=HELP):
    (folder / "inbox" / f"{name}.eml").write_text(
        f"From: {sender}\nTo: {to}\nDate: {sent}\nSubject: {subject}\nMessage-ID: <{name}@x>\n{extra}\n{body}\n")


async def ask(call, **more):
    return await call("support_queue", **({"mailbox": HELP, "as_of": FRIDAY} | more))


async def test_queue_puts_the_most_pressing_first_and_leaves_out_answered_mail(call):
    result = await ask(call)
    assert [(c["from"], c["priority"]) for c in result["conversations"]] == [
        ("Cal Winslow", "urgent"), ("Tess Albright", "high"), ("Owen Farrow", "high"), ("Ruth Penney", "normal")]
    cal, tess = result["conversations"][:2]
    assert cal["why"][0]["words"] == "allergy" and not cal["overdue"] and "ingredient label" in cal["text"]
    assert tess["unanswered_messages"] == 2 and tess["hours_waiting"] == 87 and tess["overdue"]
    assert result["answered_or_set_aside"] == 1 and result["overdue"] == 2


async def test_other_mail_is_included_only_without_a_mailbox(call):
    assert not {"Helen Marsh", "Grace Okafor"} & {c["from"] for c in (await ask(call, as_of="2026-12-20"))["conversations"]}
    everyone = await call("support_queue", as_of="2026-12-20")
    assert "Helen Marsh" in {c["from"] for c in everyone["conversations"]}
    assert "Grace Okafor" not in {c["from"] for c in everyone["conversations"]}  # Luis answered her
    assert [a["from"] for a in everyone["automated"]] == ["news@supplyweekly.example"]


async def test_decisions_last_through_a_sync_and_a_new_message_reopens(call, workspace):  # noqa: F811
    ruth = (await ask(call))["conversations"][-1]
    await call("update_support", conversation=ruth["conversation"], status="closed", priority="low", topic="Pickup times")
    await call("sync")
    result = await ask(call)
    assert "Ruth Penney" not in [c["from"] for c in result["conversations"]] and result["topics"] == {"pickup times": 1}
    eml(workspace, "again", "Ruth Penney <ruth.penney@mailbox.example>", "Fri, 11 Dec 2026 08:55:00 -0500", "Re: Saturday pickup",
        "I got sick from the milk.", "In-Reply-To: <s7@sample.example>\n")
    await call("sync")
    back = next(c for c in (await ask(call))["conversations"] if c["from"] == "Ruth Penney")
    assert (back["from"], back["status"], back["priority"]) == ("Ruth Penney", "reopened", "urgent")
    assert back["topic"] == "pickup times"


async def test_a_corrected_priority_stands_and_escalations_stay_after_a_reply(call, workspace):  # noqa: F811
    owen = next(c for c in (await ask(call))["conversations"] if c["from"] == "Owen Farrow")
    await call("update_support", conversation=owen["conversation"], status="escalated", priority="urgent", owner="Dana Whitfield")
    assert (await ask(call))["conversations"][0]["from"] in ("Owen Farrow", "Cal Winslow")
    eml(workspace, "reply", f"Riverbend <{HELP}>", "Fri, 11 Dec 2026 08:40:00 -0500", "Re: Donation", "Dana will check today.",
        "In-Reply-To: <s3@sample.example>\n", "owen.farrow@mailbox.example")
    await call("sync")
    kept = next(c for c in (await ask(call))["conversations"] if c["from"] == "Owen Farrow")
    assert (kept["status"], kept["owner"], kept["unanswered_messages"]) == ("escalated", "Dana Whitfield", 0)


async def test_shared_mail_provider_is_not_treated_as_our_own(workspace):  # noqa: F811
    profile = workspace / "profile.json"
    profile.write_text(profile.read_text().replace("riverbendpantry.example", "gmail.com"))
    eml(workspace, "g", "Pat <pat@gmail.com>", "Fri, 11 Dec 2026 08:00:00 -0500", "Hello", "Is the pantry open?")
    async with Client(build(workspace)) as client:
        call = Caller(client)  # noqa: F811
        await call("sync")
        assert "mailbox" in await call.error("support_queue", as_of=FRIDAY)
        assert "Pat" in [c["from"] for c in (await ask(call))["conversations"]]


async def test_mistakes_get_a_useful_message(call):
    assert "support_queue lists them" in await call.error("update_support", conversation="nope", status="closed")
    assert "as_of must be" in await call.error("support_queue", mailbox=HELP, as_of="Friday")
    assert "at least one hour" in await call.error("support_queue", mailbox=HELP, urgent_hours=0)


@pytest.mark.parametrize("text, found", [
    ("I can’t log in to my account", "not working"), ("You billed me twice", "money"), ("Please answer by tomorrow", "time limit"),
    ("My lawyer will be in touch", "legal"), ("What is the issue with parking?", None), ("Thanks for the lovely tour", None),
    ("Your site is down", "not working"), ("Can I drop down to one box?", None),
])
def test_signals_read_wording(text, found):
    assert ([s["signal"] for s in signals(text)] or [None])[0] == found


def test_google_copies_our_replies_only_in_chosen_conversations(workspace):  # noqa: F811
    service = google_service()
    raw = service.table[connect.GMAIL + "/messages/m1"]

    class Mail(Service):
        def get(self, url, params=None, timeout=None):
            if url == connect.GMAIL + "/messages":
                sent = params["labelIds"] == "SENT"
                self.table[url] = {"messages": [{"id": "r1", "threadId": "T1"}, {"id": "private", "threadId": "T2"}] if sent
                                   else [{"id": "m1", "threadId": "T1"}]}
            return super().get(url, params=params, timeout=timeout)

    mail = Mail({**service.table, connect.GMAIL + "/messages/r1": raw})
    connect.Google(workspace, mail).pull({"mail_labels": ["work"], "days": 30})
    assert sorted(p.name for p in (workspace / "inbox" / "google").iterdir()) == ["m1.eml", "r1.eml"]
