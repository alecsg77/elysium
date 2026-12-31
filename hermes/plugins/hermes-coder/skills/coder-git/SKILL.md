---
name: coder-git
description: Use coder_git for private GitHub clones, fetches and verified pushes in approved Coder workspaces.
---

For mapped Kanban projects the terminal resolves the task project and starts
the approved environment. Use the terminal without a workdir first and check
pwd, repository, branch and status. Ignore the local Kanban scratch path for
remote commands. Omit workspace and directory from coder_git calls, including
for fetch and push. Leave shutdown to autostop. If mapping or startup fails,
report the blocker without selecting another environment.
For unmapped legacy profiles follow the coder skill to start the workspace.
Respect project publication requirements.

- Call coder_git with action, repository (owner/name) and branch. Legacy
  profiles also supply workspace and directory. No secrets.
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
- Set workflows=true only for an explicitly authorized push changing
  workflow definitions on a project configured for it. Never request it
  for ordinary operations. Report missing permissions rather than retrying.
