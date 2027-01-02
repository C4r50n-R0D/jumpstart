# Contributing

Thank you for helping. You don't need to write code: reports from people running small organizations are just as useful.

## Good ways to help

- Follow [the 30-day guide](docs/accelerator.md) and report where you got stuck.
- Improve a skill. Each one is a plain text file at `skills/<name>/SKILL.md`.
- Add a source, such as Microsoft 365 or Apple Notes, or a file type.
- Add state, county or foundation grant sources that allow automated access.

For a large change, open an issue first so we can agree on the approach.

## Set up

You need [uv](https://docs.astral.sh/uv/).

```
uv run pytest
uv run jumpstart --workspace sample/riverbend sync
```

## What every change must keep

- **Read-only outside, person in charge:** no tool sends, posts, signs, submits or pays.
- **Sources:** answers can be traced to a file or message.
- **Little data leaves:** say in the tool's description what is sent to an outside service.
- **Private by default:** pay rates, tokens and mail attachments stay out of the graph.
- **Tests:** add one for each behavior you add or fix. Use invented data and `.example` addresses, never real people's.

By contributing you agree that your work is licensed under the [Apache License 2.0](LICENSE).
