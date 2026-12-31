![MyJumpStart. Put AI to work in your organization in 30 days.](docs/images/banner.png)

# MyJumpStart

![Downloads](https://img.shields.io/github/downloads/C4r50n-R0D/jumpstart/total?label=downloads&color=14523f)

MyJumpStart gives a small business or nonprofit a private map of its own work: who people are, what was promised, what's due, and which document proves it. An AI assistant uses that map through an MCP server and a set of skills. It's free and open source. See it on the [website](https://c4r50n-r0d.github.io/jumpstart/).

## Two versions

Both are free. The [website](https://c4r50n-r0d.github.io/jumpstart/#versions) compares them job by job.

| | Skills version | Full version |
| --- | --- | --- |
| Best for | One job at a time, from files you attach | Running your organization week to week |
| Works in | Claude on the web, your phone or your computer | The Claude desktop app on Mac or Windows |
| Keeps records | No | Yes, on your computer |
| Support email | Sorts messages you paste in or connect, and drafts replies | Sorts the inbox, drafts replies and tracks what's open |
| How to get it | In Claude, open [Plugins](https://claude.ai/customize/plugins), choose Discover and search for MyJumpStart. Needs a paid Claude plan | Follow the steps below |
| Code | [`directory` branch](https://github.com/C4r50n-R0D/jumpstart/tree/directory#readme) | This page |

The skills version is listed in Claude's plugin directory. The rest of this page is about the full version.

## Get started

You need the [Claude desktop app](https://claude.com/download) for Mac or Windows. You don't need a terminal.

1. **Download** [MyJumpStart.mcpb](../../releases/latest/download/MyJumpStart.mcpb).
2. **Double-click it** and choose Install. Leave the settings blank for now. Claude warns that file installs aren't checked by Anthropic, so install only a copy you got from here.
3. **Start a new chat and say:** "Help me get started with MyJumpStart."

Claude offers a made-up food pantry to practice on, or sets up your organization by asking a few questions. Then it opens a folder, and you drag in a few files. The first start needs the internet and can take a minute or two.

At any time, ask "What can MyJumpStart do?" It lists each job with an example you can copy, and how to connect tools like Gmail.

If double-clicking does nothing, open Claude's Settings, then Extensions, then Advanced settings, and choose Install Extension.

Things to ask the practice organization:

- "Prepare my week starting January 4, 2027."
- "Should we bid on the Community Nutrition Services RFP?"
- "Help us answer the home delivery RFI."
- "Does our Hollis grant budget meet the foundation's rules?"
- "How did our December posts do, and what should we post in January?"
- "Design a post inviting volunteers to Saturday sorting shifts."
- "Which support emails need an answer as of December 11, 2026?"
- "How are we connected to Green Valley Farms?"
- "Are timesheets ready for December 21 to January 3?"

This is version 0.10, a working MVP. The Slack, Google and Notion connections have been tested against simulated services, not yet a live account.

## Use it as a Claude plugin

The plugin adds the eleven skills to the same tools. It works in Claude Code, and in Cowork tasks that run on your own computer. You need [uv](https://docs.astral.sh/uv/getting-started/installation/) installed first, which the desktop installer above doesn't ask for. In web and phone chats only the skills load, so use the desktop installer for ordinary chats.

In Claude Code:

```
/plugin marketplace add C4r50n-R0D/jumpstart
/plugin install myjumpstart@myjumpstart
```

Every setting is optional. Then say "Help me get started with MyJumpStart." Cowork can't ask for a Slack or Notion token or a Google file, so connect those from Claude Code or the desktop installer.

**What it runs:** a small Python program on your computer, started with `uv`, which downloads the exact packages listed in `uv.lock`. It has no hooks and changes no Claude settings.

## Start with your organization

[The 30-day accelerator](docs/accelerator.md) is a step-by-step guide from first install to a weekly routine your team runs. Each step says when it's done.

## What you can add

Drop files in the "Add files here" folder and say "Update my records". Each file is moved to where it belongs. You can also put them in the folders yourself.

| Folder or file | What goes in |
| --- | --- |
| `contacts.csv` | name, email, organization, role, or a contacts export from Google or Outlook |
| `inbox/` | `.mbox` mail exports or `.eml` messages. A Google Takeout .zip works too |
| `slack/` | a Slack export (drop in the .zip) |
| `calendar/` | `.ics` calendar exports |
| `notes/` | notes in `.md`, or a Notion export (drop in the .zip) |
| `documents/` | `.docx` `.pdf` `.md` `.txt` |
| `rfps/` | RFPs, RFIs, bids and grant calls, same formats |
| `budgets/` | grant and bid budgets: `.csv` with category, item, basis, requested, match |
| `social/` | post results: `.csv` from Meta Business Suite, LinkedIn or a scheduling tool |
| `payroll/` | `staff.csv` and `timesheets.csv`, hours only |

Notes you keep in a folder, such as an Obsidian vault, don't need exporting. Say "Connect my notes" and they're read where they are, and any you change are read again before the next answer.

To connect Notion, Slack, Gmail, Google Calendar or Google Drive instead of exporting, see [docs/connect.md](docs/connect.md). For a quick look at live mail or a calendar, you can also connect it to Claude itself. Ask "How do I connect Gmail?" to compare the ways.

## Where it looks for open RFPs and RFIs

| Level | Searched for you | What you get elsewhere |
| --- | --- | --- |
| Federal | Every open notice on SAM.gov, from its daily file | |
| State | Delaware | A link to the official bid site of the other 49 states and DC |
| County | Montgomery County, Maryland. Los Angeles County and San Francisco, with their cities | Your assistant can look for the county's own page if it can search the web |
| City | New York City | The same |

These are the governments whose open bid lists we found published as open data. Every answer says which lists were searched. The first search each day downloads about 230 MB. Know another list? [Open an issue](../../issues).

## Skills

| Skill | What it does |
| --- | --- |
| `capabilities` | Shows what it can do, with example requests and ways to connect Gmail and other tools |
| `onboard` | Sets up the workspace and proves the first import works |
| `weekly-brief` | Meetings with background, deadlines, mail waiting for a reply |
| `connect-sources` | Connects your notes, Notion, Slack or Google Workspace, read-only |
| `grant-writing` | Finds grants, judges fit, writes the application, budget and reports |
| `rfp-response` | Finds open ones. RFPs, bids and quotes: go or no-go, compliance matrix and draft. RFIs: short answers that help shape the RFP |
| `start-engagement` | Turns a win into a plan with owners and dates |
| `support-inbox` | Sorts support email by urgency, drafts replies from your approved answers, tracks what's open |
| `social-media` | Reviews results, suggests posts from your own facts, keeps a content calendar |
| `post-design` | Designs a post in your brand colors from the occasion, dates and details you give, with one to three extra versions to pick from |
| `payroll-prep` | Finds timesheet problems before payroll |

## Tools

- **Set up:** `status` `set_up` `use_sample` `open_folder` `sync` `connect_slack` `connect_google` `connect_notes` `connect_notion` `disconnect` `guide`
- **Look up:** `search` `about` `how_connected` `weekly_brief`
- **Win funding and work:** `find_grants` `grant_details` `find_rfps` `notice_details` `review_rfp` `check_budget` `track_opportunity`
- **Deliver:** `start_engagement` `engagements` `set_task_status` `payroll_check`
- **Support email:** `support_queue` `update_support`
- **Social media:** `social_report` `post_ideas` `plan_post`

## Privacy

The full [privacy policy](PRIVACY.md) says what is read, where it goes and how to delete it.

- The graph is one SQLite file, `.jumpstart/graph.db`, in your workspace. It isn't encrypted, so keep the workspace on an encrypted disk.
- Passages the assistant looks up go to whichever AI provider you use.
- No tool sends, submits, posts or pays anything. Slack, Google and Notion access is read-only.
- `find_grants` sends your search words and applicant type to Grants.gov, and nothing else.
- `find_rfps` copies public bid lists to your computer and searches them there, so your words aren't sent anywhere.
- These are all the outside addresses it uses: `api.grants.gov` for grants. `s3.amazonaws.com` (SAM.gov's daily file), `data.delaware.gov`, `data.montgomerycountymd.gov`, `data.lacity.org`, `data.sf.gov` and `data.cityofnewyork.us` for bids. `slack.com`, `api.notion.com` and Google's sign-in, Gmail, Calendar and Drive addresses, only if you connect them. PyPI for Python packages.
- A connected notes folder is only read. Folders you leave out are never opened. The notes' text is also kept in the graph file, until you disconnect them.
- Sign-in tokens are kept outside the workspace: in the Claude app's secure settings, or in `~/.config/jumpstart` in files only your user account can read.
- Timesheets are read when you ask and never copied into the graph.
- Mail and documents can contain text written to mislead an assistant. The server labels them as information, but keep approvals on for any other tool that can send or pay.

## If something goes wrong

- **Claude doesn't see MyJumpStart:** in the desktop app, check it's on under Settings, Extensions. For the plugin, check that `uv --version` works in a terminal, then restart Claude.
- **The first start is slow or fails:** it needs the internet to download Python packages. Try again once you're online.
- **An answer is wrong or missing:** say "Update my records", then ask what it couldn't read.
- **Anything else:** [open an issue](../../issues) without private records in it.

## Known limits

- Connections refresh when you ask for an update, not on their own. So support email is checked when you ask, not around the clock.
- Support priorities start as guesses from wording. The assistant reads each message, and a person sends every reply.
- Microsoft 365 isn't supported yet.
- Google Sheets are skipped.
- `find_grants` covers US federal grants only.
- `find_rfps` searches every open federal notice, but only the states, counties and cities in the table above. No public list covers them all.
- Social media results come from exports. Direct connections need each platform to approve the app.
- RFP matching compares words and simple amounts, not meaning. It can flag $1,000,000 of insurance against a $2,000,000 requirement, but the assistant still has to judge each match.
- Scanned PDFs need text recognition first.
- `--http` has no sign-in and listens only on this computer. A hosted version needs accounts and separate storage per customer.

## For developers

You need [uv](https://docs.astral.sh/uv/).

To start your own from a terminal:

```
uv run jumpstart --workspace ~/MyJumpStart init --name "Your Organization" --domain yourdomain.org
```

Any other MCP client that starts local servers can run:

```
uv run --project /path/to/jumpstart jumpstart --workspace /path/to/workspace serve
```

Run the tests with `uv run pytest`. Each push to `main` rebuilds the newest installer on the `download` branch. A new version number in `manifest.json` also makes a release, which is what the download links use. The website is `docs/index.html`, served by GitHub Pages.

## Contributing and license

Reports, skills and code are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md), and [SECURITY.md](SECURITY.md) for private reports.

Licensed under the [Apache License 2.0](LICENSE). The icons and background art on the website have their own terms, listed in [NOTICE](NOTICE).
