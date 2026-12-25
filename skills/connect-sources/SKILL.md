---
name: connect-sources
description: Connect MyJumpStart to Slack or Google Workspace (Gmail, Calendar, Drive) with read-only access to chosen channels, labels and folders. Use when someone wants live data instead of exports, or a connection has stopped working.
---

# Connect Slack or Google

This needs MyJumpStart's own tools, such as `status`. If they aren't available, say so instead of guessing: they run on the person's computer, in the Claude desktop extension, Claude Code or a Cowork task on that computer, not in a web or phone chat. The plugin also needs uv installed.

Call `guide` with `connect-sources` for the setup steps on Slack's and Google's sites.

1. Ask which source first, and which channels, labels, calendars or folders. Start small. Leave out HR, health, legal and client case channels and folders.
2. Say what will happen: read-only copies are stored on this computer, and passages the assistant looks up go to its AI provider. In Slack, tell the channel's members.
3. An administrator creates the Slack app or Google project. Walk through it one step at a time, and wait for each.
4. The Slack token or Google client file goes in MyJumpStart's settings in the Claude app (Settings, then Extensions), never in the chat. If someone pastes a token in the chat, tell them to revoke it and make a new one. After they save, they may need to turn MyJumpStart off and on.
5. Call `connect_slack` with the channels, or tell them a browser window is about to open and call `connect_google`. People who installed from the command line use the commands in the guide instead.
6. Call `sync`. Read back what arrived and every warning with its fix.

`sync` refreshes the connections. Nothing refreshes by itself between syncs. To stop, confirm with the person and call `disconnect`, which also deletes the copies.

For sources not listed here, use an export. If the assistant has its own connector for the tool, it can read there directly, though the result won't be linked in the graph.
