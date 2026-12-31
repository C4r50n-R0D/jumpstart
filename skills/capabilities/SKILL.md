---
name: capabilities
description: Explain what MyJumpStart can do, with example requests to copy and how to connect Gmail, Google Calendar, Google Drive, Slack, Outlook, notes and other tools. Use for "what can you do", "what can MyJumpStart do", "show me examples", "how do I use this", "help", or "can it connect to Gmail?" To set it up, use onboard.
---

# Show what MyJumpStart can do

Goal: the person leaves with one request they can send right now. Keep it to one screen, in plain words, without tool names.

1. If MyJumpStart's own tools are available, call `status` to see whether it's set up, on the sample, what's connected and what's missing. If they aren't, say that the jobs marked * need the Claude desktop app with MyJumpStart installed, or a Claude Code or Cowork session on their computer. The rest can be done here from files they attach.
2. If they asked about one job or one tool, answer only that, with two or three examples. Otherwise show the jobs below as a short table. Put first the ones their records are ready for, and say what a job still needs, such as "add your timesheets first".
3. Make the examples theirs. Swap in a client, funder, RFP or date from their own records if you can see one. On the sample, use the sample's names and say it's made up. Never present an example as something you found.
4. Say what is connected now, then the easiest way to connect what they use.
5. End with one suggested request that would work today, and offer to do it. If nothing is set up, that is "Help me get started with MyJumpStart."

## Jobs and examples

| Job | They can say | What it needs |
| --- | --- | --- |
| Prepare the week | "Prepare my week starting Monday." | Calendar, and mail for replies owed |
| Find bids to answer * | "Find open RFPs for meal delivery in Delaware." | Nothing |
| Answer an RFP or RFI | "Should we bid on this RFP?" "Draft our answer to this RFI." | The request and a past proposal |
| Find and write grants | "Find federal grants for food pantries." "Does our budget meet the funder's rules?" | Nothing to search; the announcement and budget to write |
| Answer support email | "Which support emails need an answer first?" | Mail |
| Start and track work | "We won the contract. Set up the plan." "What's late?" | The agreement or proposal |
| Plan social posts | "How did our posts do last month, and what should we post next?" | A results export, or documents for ideas |
| Design a post | "Design a post inviting volunteers to our welcome session." | Brand colors or a logo, plus the date, time and place |
| Check timesheets | "Are timesheets ready for this pay period?" | Staff list and timesheets |
| Look something up * | "What do we know about this funder?" "How are we connected to them?" "What did my notes say about the grant?" | Contacts, mail, documents or notes |

It drafts and checks. It never sends, submits, posts, signs or pays. Mention that once.

## Connecting Gmail and other tools

Ask which tool they use, then give only the ways that fit it. Start with the first that does the job.

1. **Connect it to Claude itself.** Quickest: a few minutes. Next to the message box, press +, choose Connectors, pick Gmail, Google Calendar, Google Drive, Slack, Notion or Microsoft 365, and sign in. A workplace may need its administrator to allow it. Then they can say "Use my Gmail to show who's waiting for a reply." Claude reads there when asked, but MyJumpStart doesn't keep or link what it finds. This is Claude's own connection, and depending on the service it may be able to send or change things, so tell them to keep approvals on.
2. **Add an export.** * No administrator needed. Say "Open my folder", drag in a mail (.mbox), calendar (.ics), contacts (.csv) or Slack (.zip) export, then say "Update my records". It's kept and linked, but only as fresh as the export.
3. **Connect it to MyJumpStart.** * For Gmail, Google Calendar, Google Drive and Slack, which take an administrator about 20 minutes, and Notion, which takes a Workspace Owner about five. It's read-only, copies only the labels, channels, calendars, folders and pages they choose, and refreshes when they say "Update my records". Best for weekly use, because everything is linked. Use `connect-sources` to walk them through it.

| Tool | Ways that work | Try after connecting |
| --- | --- | --- |
| Gmail | 1, 2, 3 | "Who is waiting for a reply from us?" |
| Google Calendar | 1, 2, 3 | "Prepare me for my meetings this week." |
| Google Drive | 1, 3 | "Find our last annual report and list the results in it." |
| Slack | 1, 2, 3 | "What did we promise in the programs channel this month?" |
| Outlook and Microsoft 365 | 1, and 2 for calendar, contacts and .eml messages | "What's on my calendar this week?" |
| Obsidian, or any folder of notes | Say "Connect my notes" * | "What did I write about our cold storage plan?" |
| Notion | 1, 2 (a Markdown export, .zip), 3 | "What do my notes say about this funder?" |
| Apple Notes | 2: one note at a time, exported as Markdown | "Which of my notes mention this client?" |
| Facebook, Instagram, LinkedIn | 2: a results export | "Which posts worked best last month?" |
| Payroll | Timesheets and a staff list as .csv, hours only | "Any missing hours before payroll?" |

A connected notes folder is read where it is, needs no administrator, and stays current by itself.

For a tool not listed, suggest looking for it under Connectors, or adding an export. Don't say it works until it has. Menus change, so if a name here doesn't match their screen, ask what they see.

Never ask for a password, token or key in the chat. Suggest leaving out health, legal, personnel and client case files.
