# Connect notes, Notion, Slack and Google Workspace

## Connect notes

Say "Connect my notes". MyJumpStart finds your Obsidian vaults, or you can name any folder of Markdown, text, Word or PDF notes. You can also choose the folder under **Settings > Extensions > MyJumpStart > Notes folder**. Say which folders inside it to leave out, such as Personal.

The notes are read where they are and never changed. Notes you add, edit or delete are picked up before the next answer, without an update. If the folder can't be reached, such as an unplugged drive, the last version is kept and the answer says so.

From a terminal instead:

```
uv run jumpstart --workspace ~/MyJumpStart connect notes ~/Documents/Vault --leave-out Personal
```

## Connect Notion

You need to be a Workspace Owner in Notion. If you use it alone, you are. It takes about five minutes.

1. Open Notion's developer portal at app.notion.com/developers/connections. Under **Build**, choose **Internal connections**, then **Create a new connection**. Name it MyJumpStart and pick your workspace.
2. On its **Configuration** tab, leave only **Read content** on. Turn off updating and inserting content.
3. On its **Content access** tab, choose **Edit access** and pick the pages and databases to share. Pages inside them are included. Leave out personal, health, HR and client case pages.
4. Back on **Configuration**, copy the API token.
5. In the Claude app, paste it under **Notion token** in MyJumpStart's settings (**Settings > Extensions > MyJumpStart**), then say "Connect my Notion".

From a terminal instead, run this and paste the token when asked: `uv run jumpstart --workspace ~/MyJumpStart connect notion`

It copies the text of each shared page and the columns of database entries, such as status and due date. Attached files, comments and meeting transcripts aren't copied. When you look something up, it asks Notion for pages edited since the last check, at most every five minutes. Newly shared older pages, and pages you removed, are picked up when you say "Update my records". Notion limits how fast pages can be read, so a first copy of several hundred can take a few updates.

Without a connection, export a page as Markdown & CSV with subpages, and drop the .zip in the "Add files here" folder. That copy stays as it was on the export day.

## Before you connect Slack or Google

Both connections are read-only. You choose what is copied. Copies go into your workspace as ordinary files, and sign-in tokens go in `~/.config/jumpstart`, readable only by your user account.

In the Claude app you can do this in a chat. Say "Connect my Slack" or "Connect my Google account" and Claude takes you through it. The token and client file go in **Settings > Extensions > MyJumpStart**, never in the chat.

## Connect Slack

Each organization makes its own Slack app. Slack gives these internal apps normal reading limits, and nobody outside your organization is involved.

1. At api.slack.com/apps, choose Create New App, then From scratch, and pick your workspace.
2. Under OAuth & Permissions, add these bot token scopes: `channels:read`, `channels:history`, `users:read`, `users:read.email`. For private channels, also add `groups:read` and `groups:history`.
3. Install the app to the workspace and copy the bot token. It starts with `xoxb-`.
4. In each channel you want, type `/invite @your-app-name`.
5. In the Claude app, paste the token under **Slack bot token** in MyJumpStart's settings, then tell Claude which channels to copy.

From a terminal instead, run this in the MyJumpStart folder and paste the token when asked. It isn't shown on screen.

```
uv run jumpstart --workspace ~/MyJumpStart connect slack --channel programs --channel funding
```

Direct messages are never read. Private channels are left out unless you ask for them (`--private`). It copies 90 days unless you choose another number (`--days 30`).

Without an app, drop a Slack export .zip in the "Add files here" folder.

## Connect Google Workspace

You need a Google Workspace administrator, or permission to create a Google Cloud project.

1. At console.cloud.google.com, create a project and turn on the APIs you'll use: Gmail, Google Calendar, Google Drive.
2. Set up the OAuth consent screen with the user type **Internal**. Google doesn't ask internal apps to go through its public review.
3. Create an OAuth client of type **Desktop app** and download its JSON file.
4. In the Claude app, choose that file under **Google client file** in MyJumpStart's settings, then tell Claude which mail labels, calendars and Drive folders to copy. A browser opens for you to sign in and approve.

From a terminal instead:

```
uv run jumpstart --workspace ~/MyJumpStart connect google --client ~/Downloads/client_secret.json \
  --mail-label Work --calendar primary --drive-folder FOLDER_ID --rfp-folder FOLDER_ID
```

Paste a Drive folder's link, or its id, which is the last part of the link. Only the permissions your choices need are requested. Mail attachments aren't copied. Your sent replies are copied only for conversations in the labels you choose, so answered mail doesn't look unanswered. For support email, choose the label its messages get, such as `Support`. Drive permission covers every file you can open, because Google has no read-only permission for one folder, but MyJumpStart reads only the folders you name.

With a personal Gmail account the user type can only be External. While that project is in testing, Google ends the sign-in after 7 days, so you'd need to connect again each week.

## Refresh or stop

In a chat, say "Update my records" or "Disconnect Slack". From a terminal:

```
uv run jumpstart --workspace ~/MyJumpStart sync
uv run jumpstart --workspace ~/MyJumpStart disconnect slack
```

If a refresh fails, the last copy is kept and `sync` says why. Disconnecting deletes the token and the copies. Also remove the app in Slack or in your Google account to end its access.
