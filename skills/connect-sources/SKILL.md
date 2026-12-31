---
name: connect-sources
description: Connect MyJumpStart to someone's notes (Obsidian, Notion, a folder of notes), Slack or Google Workspace (Gmail, Calendar, Drive), read-only. Use when someone wants to add their notes, wants live data instead of exports, or a connection has stopped working.
---

# Connect notes, Slack or Google

This needs MyJumpStart's own tools, such as `status`. If they aren't available, say so instead of guessing: they run on the person's computer, in the Claude desktop extension, Claude Code or a Cowork task on that computer, not in a web or phone chat. The plugin also needs uv installed.

Call `guide` with `connect-sources` for the setup steps on Slack's and Google's sites.

## Notes

This takes a minute and needs no administrator.

1. Ask which app the notes are in, and whether any folder in it should be left out, such as Personal, health, HR or client cases.
2. **Obsidian, or any folder of notes:** call `connect_notes` without a folder. If it lists vaults, ask which one. If it finds none, ask for the folder's location, or have them choose it under Notes folder in MyJumpStart's settings (Settings, then Extensions) and call it again. On a Mac, they may be asked to let Claude use that folder.
3. **Notion:** the live connection is best, because edits show up by themselves. It takes about five minutes and needs a Workspace Owner. Take them through "Connect Notion" in the guide one step at a time. The token goes in MyJumpStart's settings, never in the chat. If someone pastes it in the chat, tell them to replace it in Notion. Then call `connect_notion`, read back a few of the page titles it returns so they can check nothing private was shared, and call `sync`. If `sync` says pages are still to be copied, call it again.
   Without a Workspace Owner, use an export: open the page to share, choose •••, then Export, then Markdown & CSV, and turn on Include subpages. Call `open_folder` and have them drag the .zip in as it is. This is a copy, so it stays as it was on the export day. A newer export replaces pages it has in common with the old one. Pages deleted in Notion stay until their old export folder is removed from the notes folder.
4. **Apple Notes:** open a note, choose File, then Export To, then Markdown, and save it in the notes folder inside the MyJumpStart folder. It's one note at a time, so suggest only the few that matter.
5. **Google Docs notes:** connect their Drive folder, below. **Other apps:** export as Markdown, text, Word or PDF into the notes folder.
6. Call `sync` and say how many notes arrived. Then prove it: `search` for something they remember writing, and show what that note is linked to.

After that there's nothing to refresh by hand for a connected folder. Notes that were added, changed or deleted are picked up before the next answer. In a connected Notion, edits are picked up within about five minutes, and pages newly shared or removed at the next `sync`. Names of people and organizations in a note link to them by themselves, and so do [[links]] between notes.

Notes are private working notes. Say when a fact comes from one, and ask before using it in a proposal, post or reply.

## Slack or Google

1. Ask which source first, and which channels, labels, calendars or folders. Start small. Leave out HR, health, legal and client case channels and folders.
2. Say what will happen: read-only copies are stored on this computer, and passages the assistant looks up go to its AI provider. In Slack, tell the channel's members.
3. An administrator creates the Slack app or Google project. Walk through it one step at a time, and wait for each.
4. The Slack token or Google client file goes in MyJumpStart's settings in the Claude app (Settings, then Extensions), never in the chat. If someone pastes a token in the chat, tell them to revoke it and make a new one. After they save, they may need to turn MyJumpStart off and on.
5. Call `connect_slack` with the channels, or tell them a browser window is about to open and call `connect_google`. People who installed from the command line use the commands in the guide instead.
6. Call `sync`. Read back what arrived and every warning with its fix.

`sync` refreshes Slack and Google. They don't refresh by themselves between syncs, and `search` says when they're more than a day old. To stop, confirm with the person and call `disconnect`, which also deletes the copies.

For sources not listed here, use an export. If the assistant has its own connector for the tool, it can read there directly, though the result won't be linked in the graph.
