---
name: coder-git
description: Use coder_git for private GitHub clones, fetches and verified pushes in approved Coder workspaces.
---

Follow the coder skill to verify and start the assigned workspace. Keep it
running throughout the job. Respect the project's publication requirements.

- Call coder_git with action, workspace name, repository (owner/name),
  directory (one child of the workspace home), and branch. No secrets.
- Clone only into an absent directory. Fetch updates origin tracking only.
  Inspect status and divergence before switching or integrating. Keep unrelated work.
- With coder_ssh use the native terminal for local Git, edits and tests.
  Verify the workspace identity and use its absolute checkout path. If SSH
  fails, stop and report the blocker. Other profiles use Coder MCP.
- Before a push inspect every outgoing commit and diff, verify audience and
  authorization, and obtain an
  independent review when required. Provide the exact clean feature HEAD as sha.
- Confirm the returned SHA and branch with GitHub MCP before opening a PR.
  Never force, merge, approve, or publish without authorization. On failure,
  check remote state before retrying. Never inspect credentials or disable gates.
- Each invocation obtains and revokes its own token. Use coder_git for every
  network Git operation. Ordinary shell commands have no persistent login.
