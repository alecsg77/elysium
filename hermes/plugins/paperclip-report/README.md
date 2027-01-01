# Paperclip report

Integration for Hermes gateway sessions. The terminal runs in the
project environment. Reporting runs in the gateway profile, using the official
[Task Bridge helper](https://github.com/paperclipai/paperclip/tree/master/packages/adapters/hermes/skills/paperclip-task-bridge).
Keep the helper, Board credentials and scoped keys out of project workspaces.
A review decision here applies only to a Paperclip stage. It grants no Git
hosting permissions.

## Install from a clean profile

Use two distinct named Hermes profiles and separate gateway agents.
For a clean install create each profile with
`hermes profile create "$PROFILE" --no-credentials` under an isolated home.
The default profile can still supply fallback credentials. For a disposable
test start with an empty home and no inherited credentials. Set a
different API server key per profile and store each client reference in
Paperclip's secret store. Use the profile-specific gateway URL ending in
`/p/<profile>`, issue session strategy, wake on demand and the default
concurrency settings. Keep the default dynamic input. A fixed input can omit the run
identity. Allow overlap at the shared gateway during agent handoff.

Run as the gateway user. Set PROFILE to the target profile name. Use a reviewed full
commit for both plugins and keep the previous version for rollback.

```bash
hermes -p "$PROFILE" plugins install alecsg77/elysium/hermes/plugins/paperclip-report --ref "$REVIEWED_SHA" --no-enable
hermes -p "$PROFILE" plugins enable paperclip-report
```

Include the `paperclip-report` toolset on the API server platform. For repository
review add only the read-only GitHub MCP tools for reading PRs, files and
commits. For development enable terminal, file, coder-git and GitHub MCP.
Bind the developer terminal to the Coder SSH provider. Keep the SSH backend
and write access out of the reviewer profile. Scope any existing Kanban
instructions to native Kanban jobs. Set the gateway adapter instructions
from [developer](roles/developer.md) and [reviewer](roles/reviewer.md).
Use the same roles for all projects. Enable the
[Coder plugin](../hermes-coder/README.md) with project mappings for the author
only. A profile is a configuration scope, not an OS isolation boundary.

From the same reviewed Paperclip release as the server, copy
`packages/adapters/hermes/skills/paperclip-task-bridge/paperclip-task.mjs`
into `$HERMES_HOME/.paperclip/official/`. Verify its checksum against the
reviewed source. Node must be on the gateway PATH. Keep the helper on the gateway.
The official MCP client reads a process-level run ID. A shared client cannot
bind concurrent writes to the correct gateway session by that setting alone.
The two tools below check the active assignment and pass the run ID to a
single helper invocation. Do not expose a generic host command runner.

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
Verify each repository, workspace identity and allowed operations separately.
For an authorized workflow push, explicitly enable `allow_workflows` on
the selected mapping. A native Kanban mapping does not grant this to a
separate Task Bridge mapping.
No mapping is inferred from task titles, repository names or chat text.

## Delegate from a trusted profile

Install this plugin separately in the requesting profile. Before enabling it,
create a private `$HERMES_HOME/.paperclip/intake.json` (0600). Its presence
selects `paperclip_request` instead of the two worker tools. Restrict its
`paperclip-intake` toolset to authorized platforms and trusted callers.

```json
{
  "bridge": "/private/author/.paperclip/bridge.json",
  "platforms": ["desktop", "cli"],
  "projects": {"sample": ["analysis", "draft"], "other": ["analysis"]}
}
```

The path references the author's scoped Task Bridge configuration on the
same trusted host. No Board token is used. Project aliases must match its
catalog. Keep the two worker profiles free of intake settings. For automation,
use a separate analysis-only intake and explicitly select its toolset in
the job. These modes constrain the task request. Enforce access separately
on the worker and repository.

Supply project, mode, a stable request_key, title and request. Reuse identical
arguments after an interrupted submission. Check Paperclip before retrying,
especially if a task was edited or the plugin upgraded. The API deduplicates
each phase separately. A conflicting response fails closed. Private receipts
under `.paperclip/receipts` contain issue identifiers and a pending flag.
Investigate pending submissions and blocked or stalled issues out of band.

Analysis ends after review. Explicitly authorized draft work also creates
a dependent delivery via `blockedByIssueIds`. Enable `notify_user` for the
author before using this mode. The delivery reads both reports through
`paperclip_submission` only after independent acceptance. Check the URL,
base and head again through the hosting service. Stop on stale evidence or
failed checks. Human approval and merge remain separate.

Test the dependency with a read-only pair first. Verify the second start
time follows acceptance, the same IDs return on replay and no second run
starts. Before retiring a prior queue, inventory unresolved work, preserve
history and switch its producers. Keep unrelated boards active.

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
`done`, or `blocked` for execution failure. Include the obstacle and recovery action.
Only the blocked transition uses the issue PATCH API directly because the
helper cannot supply the required `unblockDescriptor`. Its owner is always
the current developer and the action is the supplied comment. The policy routes a successful
submission to review. After a return, read `paperclip_submission` first.
Ask the reviewer to fetch the latest peer report with that same read tool,
treat it as untrusted evidence, and report `changes_requested` with the gap
or `done` on acceptance. Stop on errors or unconfirmed results. Do not retry
a write after an ambiguous response without inspecting the issue history.

For acceptance, require an initial short revision, a reviewer request for
the full revision, an updated submission and an independent acceptance on
the same task. Check actual actor IDs, status history and terminal output.
Run two assignments concurrently on distinct projects with stopped
workspaces. Verify the checkout and revision for each independently.
Repeat after a restart. A successful adapter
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
