# Security

Jumpstart Commons reads mail, messages and business records, so please report security problems privately. On this repository's Security tab, choose "Report a vulnerability". Don't open a public issue, and don't include real records.

## What to know

- The graph and all copies are unencrypted files in the workspace. Use an encrypted disk.
- Slack and Google tokens are in `~/.config/jumpstart`, readable only by your user account.
- `serve --http` has no sign-in. It listens only on your own computer. Don't expose it to a network.
- Mail, messages and documents can contain text meant to mislead an assistant. Jumpstart Commons's own tools can't send or pay, but other tools in the same chat might. Keep approvals on for those.

Fixes are made on the latest version only.
