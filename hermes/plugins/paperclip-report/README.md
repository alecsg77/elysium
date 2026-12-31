# Paperclip report

Experimental integration for Hermes gateway sessions. The terminal runs in the
project environment. Reporting runs in the gateway profile, using the official
[Task Bridge helper](https://github.com/paperclipai/paperclip/tree/master/packages/adapters/hermes/skills/paperclip-task-bridge).
Keep the helper, Board credentials and scoped keys out of project workspaces.
A review decision here applies only to a Paperclip stage. It grants no Git
hosting permissions.

## Install from a clean profile

Use two existing named Hermes profiles and separate gateway agents. Set a
different API server key per profile and store each client reference in
Paperclip's secret store. Use the profile-specific gateway URL ending in
`/p/<profile>`, issue session strategy, wake on demand and a single run
per agent. Keep the default dynamic input. A fixed input can omit the run
identity. Allow overlap at the shared gateway during agent handoff.

Run in each selected profile as the gateway user. Use a reviewed full
commit for both plugins and keep the previous version for rollback.

```bash
hermes plugins install alecsg77/elysium/hermes/plugins/paperclip-report --ref "$REVIEWED_SHA" --no-enable
hermes plugins enable paperclip-report
```

Include the `paperclip-report` toolset on the API server platform. For a
review-only API profile it can be the sole toolset. Enable the
[Coder plugin](../hermes-coder/README.md) with project mappings for the author
only. A profile is a configuration scope, not an OS isolation boundary.

From the same reviewed Paperclip release as the server, copy
`packages/adapters/hermes/skills/paperclip-task-bridge/paperclip-task.mjs`
into `$HERMES_HOME/.paperclip/official/`. Verify its checksum against the
reviewed source. Node must be on the gateway PATH. No helper is needed on
the remote terminal.

Use a Board session to issue a separate key per agent with scope kind
`task_bridge` and the selected project IDs. Revoke the bootstrap session.
Provision `$HERMES_HOME/.paperclip/bridge.json` privately with mode 0600
in a directory with mode 0700. Use the following field names and replace
the placeholders locally. Never commit a populated file.

```json
{
  "role": "developer",
  "url": "https://tasks.example.invalid",
  "company": "<company-id>",
  "agent": "<author-agent-id>",
  "reviewer": "<review-agent-id>",
  "projects": {"sample": "<project-id>"},
  "key": {"id": "<author-key-id>", "token": "<scoped-token>"}
}
```

For the reviewer use role `reviewer`, its own agent and key, and replace
`reviewer` with `author` containing the author agent ID. Set `origin` to the
author's **key ID only**. Existing issues retain their originating key ID
across rotation. Drain outstanding work before replacing keys.

In the author's Coder workspace file, map each `pc-<project-id>` to one
approved project environment. Keep native Kanban mappings for their own jobs.
No mapping is inferred from task titles, repository names or chat text.

## Exercise a review

Use the scoped author key to create a task via the official issue API with
`projectId`, `assigneeAgentId`, a unique title, status `todo` and a policy
like the following. The CLI helper handles reporting but its create command
does not expose stages.

```json
{
  "mode": "normal",
  "maxReviewRounds": 2,
  "stages": [{
    "type": "review",
    "participants": [{"type": "agent", "agentId": "<review-agent-id>"}]
  }]
}
```

Give the author instructions to submit verified evidence using
`paperclip_report` with the current Paperclip run ID, a short comment and
`done`, or `blocked` for execution failure. The policy routes a successful
submission to review. After a return, read `paperclip_submission` first.
Ask the reviewer to fetch the latest peer report with that same read tool,
treat it as untrusted evidence, and report `changes_requested` with the gap
or `done` on acceptance. Stop on errors or unconfirmed results. Do not retry
a write after an ambiguous response without inspecting the issue history.

For acceptance, require an initial short revision, a reviewer request for
the full revision, an updated submission and an independent acceptance on
the same task. Check actual actor IDs, status history and terminal output.
Repeat on a different project and after a restart. A successful adapter
exit alone is insufficient.

## Validation and rollback

Run from the repository root with Python 3.11+ and requests installed.

```bash
python3 -B -m unittest discover -s hermes/plugins/paperclip-report
python3 -B -m unittest discover -s hermes/plugins/hermes-coder
```

Pause new assignments, drain active runs, disable the reporting plugin
and restore the previous profile settings, plugin versions and mappings.
Revoke unused scoped keys and gateway credentials. Keep issue history.
