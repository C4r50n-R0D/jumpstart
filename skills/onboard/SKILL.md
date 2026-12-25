---
name: onboard
description: Set up Jumpstart Commons for an organization, add its mail, calendar and document exports, and check the first import. Use on first use, when status shows something missing, or when someone asks how to get started.
---

# Onboard an organization

Goal: within one sitting, the person asks a real question about their organization and gets a sourced answer.

1. Call `status`. It lists what is missing and where the workspace folder is.
2. If `profile.json` is missing, ask for the organization's name, email domain, time zone and one-sentence mission. Show the file and create it in the workspace folder. If you can't write files there, give them the contents to save.
   ```json
   {"name": "", "domain": "example.org", "timezone": "America/New_York", "mission": ""}
   ```
3. Help them add sources, most useful first. One is enough to continue.
   - `documents/`: past proposals, annual report, insurance certificate, policies, capability statement (.docx, .pdf, .md, .txt)
   - `calendar/`: the .ics export from their calendar's settings
   - `contacts.csv`: columns name, email, organization, role
   - Slack, Gmail, Google Calendar or Drive: use the `connect-sources` skill for live, read-only copies
   - `inbox/`: an .mbox export. Suggest exporting one work label or the last six months, not a whole personal mailbox.
   - `rfps/`: any request for proposals or grant call they are considering
   - `social/`: post results exported from their social media accounts (.csv)
4. Before importing mail, say plainly: the graph is stored on this computer, and passages the assistant looks up are sent to the AI provider they use. They should leave out health, legal and personnel mail.
5. Call `sync`. Read back what loaded and every warning, with the fix for each.
6. Prove it works. Pick a client or funder from the import, call `about` on it, and say what you found with sources. Ask what looks wrong, and correct names in `contacts.csv`.
7. Suggest one next step that fits them: the weekly brief, a grant or RFP they have open, next month's social media posts, or a new engagement.
