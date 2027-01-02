# Privacy policy

Last updated December 31, 2026. This covers the MyJumpStart plugin and desktop extension.

**The short version:** MyJumpStart runs on your computer. The people who make it receive none of your data. There are no accounts, analytics or tracking.

## What it reads

Only what you add or connect: mail, calendars, contacts, documents, budgets, social media results and timesheets you put in its folder, and the Slack channels, Gmail labels (with your sent replies in those conversations), Google calendars and Drive folders you choose, the Notion pages you share with it, and the notes folder you connect, except the folders in it you leave out. These can include personal information about your staff, clients and contacts. Leave out health, legal, personnel and client case records.

## Where it goes

| What | Where | Why |
| --- | --- | --- |
| Your records and the graph built from them | Your MyJumpStart folder, not encrypted | To answer your questions |
| Passages needed for an answer | The AI provider you use, such as Anthropic | The assistant reads them to reply. That provider's own terms apply. |
| Grant search words and applicant type | Grants.gov | Only when you search for grants |
| A request for each public list of open bids, without your search words | SAM.gov's daily file on Amazon S3, and the open data sites of Delaware, Montgomery County (Maryland), Los Angeles, San Francisco and New York City | Only when you search for RFPs. The lists are searched on your computer. |
| Requests for the items you chose | Slack, Google and Notion, read-only. A connected Notion is also asked for recent edits when you look something up, without your words | Only if you connect them |
| Sign-in tokens | Claude's settings, or `~/.config/jumpstart` | To keep a connection working. Each is sent only to the service it belongs to. |

Installing or updating also downloads Python packages from PyPI, and Python itself if it's missing.

Data from Google is used only to answer your questions. It isn't sold, used for ads or passed to anyone else, apart from the passages your AI provider reads.

## How long it's kept

Until you delete it. Disconnecting Slack, Google or Notion deletes its copies and saved sign-in, and the next update clears them from the graph. Disconnecting notes clears them from the graph and leaves the notes themselves alone. Deleting your MyJumpStart folder removes everything else. Uninstalling doesn't delete that folder.

## Children

MyJumpStart is for organizations. It isn't intended for anyone under 18.

## Questions

Open an issue on [this project's GitHub page](https://github.com/C4r50n-R0D/jumpstart/issues), without including private records. Report security problems the way [SECURITY.md](SECURITY.md) describes. Changes to this policy are recorded in the project's history.
