---
name: onboard
description: Set up MyJumpStart for an organization, try the sample, add files, and check the first import. Use on first use, when status shows something missing, or when someone asks how to get started.
---

# Get someone started

This needs MyJumpStart's own tools, such as `status`. If they aren't available, say so instead of guessing: they run on the person's computer, in the Claude desktop extension, Claude Code or a Cowork task on that computer, not in a web or phone chat. The plugin also needs uv installed.

Goal: within one sitting, the person asks a real question about their organization and gets a sourced answer. Assume they have never used a terminal. Do every step in the chat, one question at a time, and don't mention tool names.

1. Call `status`. If setup is needed, offer two choices: try it with a made-up food pantry first (about a minute), or start with their own organization.
2. **Sample:** call `use_sample` with on. Offer the three questions it returns, answer the one they pick, and say it comes from the sample. When they're ready for their own, call `use_sample` with off.
3. **Their organization:** ask for its name, website or email domain, city (work out the time zone) and a one-sentence mission. Read it back, then call `set_up`.
4. Say plainly, before any files go in: records stay on this computer, and passages the assistant looks up go to the AI provider they use. Leave out health, legal, personnel and client case files.
5. Call `open_folder`. A folder opens on their screen. Ask them to drag in three to five files they already have, such as a past proposal, an annual report, a policy, or an RFP or RFI they're considering, and to say when they're done. One file is enough. If no folder appears, give them its path.
6. Call `sync`. Say where each file went, what loaded, and the fix for each warning.
7. Prove it works. Pick a client or funder from the import, call `about` on it, and say what you found with sources. Ask what looks wrong.
8. Offer one next step that fits them: the weekly brief, a grant or RFP they have open, next month's posts, or a new engagement. Then offer one more source:
   - Calendar: an .ics export from their calendar's settings, dragged into the same folder
   - Contacts: a .csv with columns name, email, organization, role
   - Mail: an .mbox export of one work label or the last six months, not a whole personal mailbox. A Google Takeout .zip works as it is.
   - Notes: an Obsidian vault or a folder of notes. Offer "Connect my notes", which takes a minute. Notion can be connected in about five minutes with the `connect-sources` guide.
   - Slack, Gmail, Google Calendar or Drive kept up to date: the `connect-sources` guide. It takes an administrator about 20 minutes, so don't start with it.
9. Finish by telling them they can ask "What can MyJumpStart do?" at any time for every job, with examples and ways to connect their tools.
