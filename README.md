![MyJumpStart. Put AI to work in your organization in 30 days.](docs/images/banner.png)

# MyJumpStart

MyJumpStart gives a small business or nonprofit a private map of its own work: who people are, what was promised, what's due, and which document proves it. An AI assistant uses that map through an MCP server and a set of skills. It's free and open source.

This is version 0.3, a working MVP. It reads exported files, and it can keep read-only copies from Slack and Google Workspace up to date. The connections have been tested against simulated services, not yet a live account.

## Try the sample in five minutes

You need [uv](https://docs.astral.sh/uv/). From this folder:

```
uv run jumpstart --workspace sample/riverbend sync
```

That imports Riverbend Food Pantry, a made-up nonprofit with mail, Slack channels, a calendar, documents, an open RFP, a grant call, a budget, social media results and timesheets. To use it in Claude Code:

```
claude plugin marketplace add ./
claude plugin install jumpstart-kit@jumpstart --config workspace="$PWD/sample/riverbend"
```

Then ask:

- "Prepare my week starting January 4, 2027."
- "Should we bid on the Community Nutrition Services RFP?"
- "Does our Hollis grant budget meet the foundation's rules?"
- "How did our December posts do, and what should we post in January?"
- "How are we connected to Green Valley Farms?"
- "Are timesheets ready for December 21 to January 3?"

Any other MCP client that starts local servers can run:

```
uv run --project /path/to/jumpstart jumpstart --workspace /path/to/workspace serve
```

## Start with your organization

[The 30-day accelerator](docs/accelerator.md) is a step-by-step guide from first install to a weekly routine your team runs. Each step says when it's done.

## Use your own data

```
uv run jumpstart --workspace ~/jumpstart-workspace init --name "Your Organization" --domain yourdomain.org
```

Add exports to the folders it creates, then run `sync`. The `onboard` skill walks through this.

| Folder or file | What goes in |
| --- | --- |
| `contacts.csv` | name, email, organization, role |
| `inbox/` | `.mbox` mail exports or `.eml` messages |
| `slack/` | an unzipped Slack export |
| `calendar/` | `.ics` calendar exports |
| `documents/` | `.docx` `.pdf` `.md` `.txt` |
| `rfps/` | RFPs and grant calls, same formats |
| `budgets/` | grant and bid budgets: `.csv` with category, item, basis, requested, match |
| `social/` | post results: `.csv` from Meta Business Suite, LinkedIn or a scheduling tool |
| `payroll/` | `staff.csv` and `timesheets.csv`, hours only |

To connect Slack, Gmail, Google Calendar or Google Drive instead of exporting, see [docs/connect.md](docs/connect.md).

## Skills

| Skill | What it does |
| --- | --- |
| `onboard` | Sets up the workspace and proves the first import works |
| `weekly-brief` | Meetings with background, deadlines, mail waiting for a reply |
| `connect-sources` | Connects Slack or Google Workspace, read-only |
| `grant-writing` | Finds grants, judges fit, writes the application, budget and reports |
| `rfp-response` | Go or no-go, compliance matrix, draft built from your evidence |
| `start-engagement` | Turns a win into a plan with owners and dates |
| `social-media` | Reviews results, suggests posts from your own facts, keeps a content calendar |
| `payroll-prep` | Finds timesheet problems before payroll |

## Tools

- **Look up:** `status` `sync` `search` `about` `how_connected` `weekly_brief`
- **Win funding and work:** `find_grants` `grant_details` `review_rfp` `check_budget` `track_opportunity`
- **Deliver:** `start_engagement` `engagements` `set_task_status` `payroll_check`
- **Social media:** `social_report` `post_ideas` `plan_post`

## Privacy

- The graph is one SQLite file, `.jumpstart/graph.db`, in your workspace. It isn't encrypted, so keep the workspace on an encrypted disk.
- Passages the assistant looks up go to whichever AI provider you use.
- No tool sends, submits, posts or pays anything. Slack and Google access is read-only.
- `find_grants` sends your search words and applicant type to Grants.gov, and nothing else.
- Sign-in tokens are kept in `~/.config/jumpstart`, outside the workspace, in files only your user account can read.
- Timesheets are read when you ask and never copied into the graph.
- Mail and documents can contain text written to mislead an assistant. The server labels them as information, but keep approvals on for any other tool that can send or pay.

## Known limits

- Connections refresh when you run `sync`, not on their own. Microsoft 365 isn't supported yet.
- Google Sheets are skipped.
- `find_grants` covers US federal grants only.
- Social media results come from exports. Direct connections need each platform to approve the app.
- RFP matching compares words, not meaning. The skill has the assistant judge each match.
- Scanned PDFs need text recognition first.
- `--http` has no sign-in and listens only on this computer. A hosted version needs accounts and separate storage per customer.

## Development

```
uv run pytest
```

## Contributing and license

Reports, skills and code are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md), and [SECURITY.md](SECURITY.md) for private reports.

Licensed under the [Apache License 2.0](LICENSE).
