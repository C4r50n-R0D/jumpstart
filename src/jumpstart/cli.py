"""Command line: jumpstart init | connect | disconnect | sync | serve"""

from __future__ import annotations

import argparse
import getpass
import json
import sys
from pathlib import Path

from . import connect, work
from .ingest import ImportProblem, Importer, load_profile
from .server import build, database, workspace_from
from .store import Store

FOLDERS = ("inbox", "slack", "calendar", "documents", "rfps", "budgets", "social", "payroll")


def main() -> int:
    parser = argparse.ArgumentParser(prog="jumpstart", description=__doc__)
    parser.add_argument("--workspace", help="folder with the exports (or set JUMPSTART_WORKSPACE)")
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init", help="create an empty workspace")
    init.add_argument("--name", required=True)
    init.add_argument("--domain", default="", help="email domain, such as example.org")
    init.add_argument("--timezone", default="America/New_York")
    init.add_argument("--mission", default="")
    add = commands.add_parser("connect", help="connect Slack or Google Workspace, read-only")
    sources = add.add_subparsers(dest="source", required=True)
    slack = sources.add_parser("slack", help="copy chosen channels")
    slack.add_argument("--channel", action="append", required=True, help="channel name; repeat for more")
    slack.add_argument("--days", type=int, default=90)
    slack.add_argument("--private", action="store_true", help="allow private channels the app was invited to")
    google = sources.add_parser("google", help="copy chosen mail labels, calendars and Drive folders")
    google.add_argument("--client", required=True, type=Path, help="OAuth client file (Desktop app) from your Google Cloud project")
    google.add_argument("--mail-label", action="append", default=[], help="Gmail label; repeat for more")
    google.add_argument("--calendar", action="append", default=[], help="calendar id, or primary")
    google.add_argument("--drive-folder", action="append", default=[], help="Drive folder id for documents")
    google.add_argument("--rfp-folder", action="append", default=[], help="Drive folder id for RFPs and grant calls")
    google.add_argument("--days", type=int, default=180, help="how far back to copy mail")
    drop = commands.add_parser("disconnect", help="forget a sign-in and delete what it copied")
    drop.add_argument("source", choices=("slack", "google"))
    commands.add_parser("sync", help="refresh connections and import the workspace")
    serve = commands.add_parser("serve", help="run the MCP server")
    serve.add_argument("--http", type=int, metavar="PORT",
                       help="serve on this computer over HTTP instead of stdio. There is no sign-in, so it only "
                            "listens on 127.0.0.1")
    args = parser.parse_args()
    workspace = workspace_from(args.workspace)
    try:
        if args.command == "init":
            profile = workspace / "profile.json"
            if profile.exists():
                raise ImportProblem(f"{profile} already exists. Edit it instead.")
            for folder in FOLDERS:
                (workspace / folder).mkdir(parents=True, exist_ok=True)
            profile.write_text(json.dumps({"name": args.name, "domain": args.domain, "timezone": args.timezone,
                                           "mission": args.mission}, indent=2) + "\n", "utf-8")
            print(f"Created {workspace}. Add your exports, then run: jumpstart sync")
        elif args.command == "connect":
            load_profile(workspace)
            if args.source == "slack":
                token = getpass.getpass("Slack bot token (starts with xoxb-, not shown): ").strip()
                if not token.startswith("xoxb-"):
                    raise connect.ConnectionProblem("That isn't a bot token. See 'Connect Slack' in docs/connect.md.")
                connect.save_secret(workspace, "slack", {"token": token})
                try:
                    who = connect.Slack(workspace).call("auth.test")
                except connect.ConnectionProblem:
                    connect.secret_file(workspace, "slack").unlink()
                    raise
                chosen = {"channels": [c.lstrip("#") for c in args.channel], "days": args.days, "private": args.private}
                print(f"Connected to {who.get('team')}.")
            else:
                chosen = {"mail_labels": args.mail_label, "calendars": args.calendar, "drive_folders": args.drive_folder,
                          "rfp_folders": args.rfp_folder, "days": args.days}
                if not connect.google_scopes(chosen):
                    raise connect.ConnectionProblem("Choose at least one mail label, calendar or Drive folder.")
                if not args.client.is_file():
                    raise connect.ConnectionProblem(f"No client file at {args.client}. See docs/connect.md.")
                connect.google_sign_in(workspace, args.client, chosen)
                print("Connected to Google.")
            connect.save_settings(workspace, args.source, chosen)
            print("Now run: jumpstart sync")
        elif args.command == "disconnect":
            connect.disconnect(workspace, args.source)
            print(f"Forgot the {args.source.title()} sign-in and deleted its copies. Run sync to clear them from the "
                  "graph, and remove the app in your account settings to end its access.")
        elif args.command == "sync":
            load_profile(workspace)
            pulled, warnings = connect.pull_all(workspace)
            with Store(database(workspace)) as store:
                result = Importer(store, workspace).run()
            result["warnings"] = warnings + result["warnings"]
            print(json.dumps({"pulled": pulled, **result}, indent=2))
        else:
            server = build(workspace)
            if args.http:
                server.run(transport="streamable-http", host="127.0.0.1", port=args.http)
            else:
                server.run()
    except (ImportProblem, work.Problem, connect.ConnectionProblem) as problem:
        print(problem, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
