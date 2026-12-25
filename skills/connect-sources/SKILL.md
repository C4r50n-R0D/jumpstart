---
name: connect-sources
description: Connect Jumpstart Commons to Slack or Google Workspace (Gmail, Calendar, Drive) with read-only access to chosen channels, labels and folders. Use when someone wants live data instead of exports, or a connection has stopped working.
---

# Connect Slack or Google

Read `${CLAUDE_PLUGIN_ROOT}/docs/connect.md` for the steps and commands.

1. Ask which source first, and which channels, labels, calendars or folders. Start small. Leave out HR, health, legal and client case channels and folders.
2. Say what will happen: read-only copies are stored in the workspace on this computer, and passages the assistant looks up go to its AI provider. In Slack, tell the channel's members.
3. An administrator creates the Slack app or Google project. Walk through it one step at a time.
4. The person runs the `connect` command in their own terminal. Never ask them to paste a token, password or client file into the chat. If they do, tell them to revoke it and make a new one.
5. Call `sync`. Read back what arrived and every warning with its fix.

`sync` refreshes the connections. Nothing refreshes by itself between syncs. To stop, they run `jumpstart disconnect slack` or `jumpstart disconnect google`, which also deletes the copies.

For sources not listed here, use an export. If the assistant has its own connector for the tool, it can read there directly, though the result won't be linked in the graph.
