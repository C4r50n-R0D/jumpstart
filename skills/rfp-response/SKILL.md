---
name: rfp-response
description: Decide whether to bid on an RFP or grant call, then build a compliance matrix and draft the response from the organization's own evidence. Use when someone shares an RFP, RFQ, NOFO or grant application, or asks "should we go for this?"
---

# Respond to an RFP or grant call

This needs MyJumpStart's own tools, such as `status`. If they aren't available, say so instead of guessing: they run on the person's computer, in the Claude desktop extension, Claude Code or a Cowork task on that computer, not in a web or phone chat. The plugin also needs uv installed.

Never claim experience, numbers, certifications or partners that a source doesn't show. A visible gap is useful. An invented answer can cost the award or breach the contract.

## 1. Read it

1. Make sure the file is in `rfps/`, then call `sync` and `review_rfp`.
2. Read the RFP itself too. `review_rfp` only lists sentences with must, shall or required. Add scoring criteria, forms, page limits and submission format.
3. Judge every result yourself. `match` means shared words, not a met requirement, so compare amounts, dates, languages and expiry dates with the passage. For each `no match`, `search` once more in other words before you call it a gap.

## 2. Go or no-go

Give a recommendation in one paragraph, then a table of requirement, status (met, partly met, not met, unknown), evidence with its source, and the fix with its owner. Cover:

- **Eligibility**: anything not met that can't be fixed before the deadline is a no-go
- **Fit**: does it match the mission and past work?
- **Capacity**: check `weekly_brief` and `engagements` for the same period
- **Money**: does the award cover the true cost, including overhead and matching funds?
- **Relationship**: use `how_connected` and `about` for the funder. Check for messages that answer or change a requirement.

Stop here and let the person decide. Then call `track_opportunity`.

## 3. Draft

1. Outline in the RFP's own order, using its headings and numbering.
2. For each section, `search` for evidence, then draft. Put the source in brackets after each factual claim so a reviewer can check it, and remove the brackets in the final copy.
3. Mark every gap as `[NEEDED: what, from whom, by when]`. Never fill one with a guess, including prices.
4. Draft requests for letters of support, quotes and certificates for the person to send.

## 4. Check

Go through every requirement and name the page that answers it. Recheck page limits, forms, signatures and the deadline with its time zone. The person approves, signs and submits.
