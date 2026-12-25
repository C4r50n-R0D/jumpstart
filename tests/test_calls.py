"""Reading RFPs, RFIs and bids."""

import pytest
from test_jumpstart import anyio_backend, call, workspace  # noqa: F401

from jumpstart.calls import kind_of, mark_headings, not_mentioned, scoring, sentences, shortfalls
from jumpstart.start import CALL

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize("opening, kind", [
    ("Request for Information: cold storage. An RFP may follow.", "RFI"),
    ("Sources Sought Notice for janitorial services", "RFI"),
    ("RFP 2027-04 Nutrition. It follows our earlier RFI.", "RFP"),
    ("Request for Qualifications for architects", "RFQ"),
    ("Request for Quotations: tires", "RFQ"),
    ("Invitation to Bid 12: road salt", "bid"),
    ("Rural Health Grant 2027", "grant"),
    ("Minutes of the board", "unclear"),
])
def test_the_kind_comes_from_what_is_named_first(opening, kind):
    assert kind_of("", opening) == kind
    assert bool(CALL.search(opening)) or kind in ("grant", "unclear")


def test_amounts_that_are_too_low():
    policy = "General liability: $1,000,000 per occurrence, $2,000,000 aggregate. Open for nine years."
    assert shortfalls("Insurance of at least $2,000,000 per occurrence.", policy) == [
        "Asks for $2,000,000 per occurrence. This passage says $1,000,000 per occurrence."]
    assert shortfalls("Insurance of at least $1 million per occurrence.", policy) == []
    assert shortfalls("At least ten years of experience.", policy) == ["Asks for ten years. This passage says nine years."]
    assert shortfalls("At least five years of experience.", policy) == []
    assert shortfalls("The award is $5,000,000.", policy) == []


def test_words_the_evidence_leaves_out():
    assert not_mentioned("Education must be offered in English and Haitian Creole.", "education in English") == ["haitian", "creole"]


def test_scoring_in_common_forms():
    text = "Evaluation criteria\nExperience: 30 points\nPrice (25 pts)\n• Work plan ....... 45 points\n"
    assert [(s["item"], s["points"]) for s in scoring(text)] == [("Experience", 30), ("Price", 25), ("Work plan", 45)]
    assert [s["points"] for s in scoring("Proposals are scored as follows.\nTechnical approach 60%\nCost 40%")] == [60, 40]
    assert scoring("We served 40% more people.\nIndirect costs may not exceed 10 percent of direct costs.") == []


def test_headings_in_plain_text_from_a_pdf():
    text = "Classes start in May.\nVendor Requirements\nThe vendor must be certified by the League of American\nBicyclists.\n"
    assert sentences(mark_headings(text))[-1] == (
        "Vendor Requirements", "The vendor must be certified by the League of American Bicyclists.")


async def test_rfp_review_separates_rules_and_flags_shortfalls(call):  # noqa: F811
    review = await call("review_rfp", document="Community Nutrition Services RFP")
    assert (review["kind"], review["points_total"]) == ("RFP", 100)
    assert "The narrative must not exceed ten pages." in review["submission_rules"]
    assert review["money"] == ["The award is up to $180,000 for twelve months starting March 1, 2027."]
    by = {r["requirement"].split()[0] + str(r["number"]): r for r in review["requirements"]}
    insurance = next(r for r in by.values() if "liability" in r["requirement"])
    assert insurance["evidence_match"] == "may fall short" and "$1,000,000 per occurrence" in insurance["check"][0]
    creole = next(r for r in by.values() if "Creole" in r["requirement"])
    assert "haitian, creole" in creole["check"][0]
    truck = next(r for r in by.values() if "refrigerated" in r["requirement"])
    assert "two market days a week" in truck["messages"][0]["passage"]
    assert any("binding quote" in m["text"] for m in review["messages_about_it"])


async def test_an_rfi_is_not_treated_as_a_bid(call):  # noqa: F811
    review = await call("review_rfp", document="Home-Delivered Groceries for Older Adults RFI")
    assert review["kind"] == "RFI" and "No contract is awarded" in review["what_it_is"]
    assert len([r for r in review["requirements"] if r["kind"] == "question"]) == 6
    assert any("five pages" in rule for rule in review["submission_rules"])
    assert review["dates"][0]["date"] == "2027-01-29"
