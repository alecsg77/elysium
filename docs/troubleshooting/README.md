# Troubleshooting

Guides and knowledge base for diagnosing and resolving cluster issues.

## Contents

- **[Resolve a deployment issue](../runbooks/issue-resolution.md)** - Five diagnostic checks, investigation record and recovery decisions
- **[Known Issues and Troubleshooting](known-issues.md)** - Searchable KB of common problems, symptoms, root causes, and verified resolutions
- **[Web-Based Troubleshooting Workflow](web-troubleshooting.md)** - Investigate and track cluster issues on GitHub
- **[Coder HelmRelease Timeout](coder-helmrelease-timeout.md)** - Specific investigation and resolution for memory-constrained upgrades

## Quick Links

### Creating Issues
- **New Issue**: https://github.com/alecsg77/elysium/issues/new/choose
- **Templates**: Bug Report, Troubleshooting Request, Feature Request

### Working with an agent
- Start with [the repository guide](../../AGENTS.md).
- Use [troubleshoot-flux](../../.agents/skills/troubleshoot-flux/SKILL.md) for read-only diagnosis.
- Use [resolve-issue](../../.agents/skills/resolve-issue/SKILL.md) to coordinate a correction and verify recovery.

## Issue Categories

See [Known Issues](known-issues.md) for:
- Flux CD issues (HelmRelease timeouts, variable substitution, Git sync)
- Kubernetes issues (Pod crashes, ImagePull errors, resource constraints)
- Helm installation failures
- Storage and PVC issues
- Application-specific problems
