# Troubleshooting

Guides and knowledge base for diagnosing and resolving cluster issues.

## Contents

- **[Known Issues and Troubleshooting](known-issues.md)** - Searchable KB of common problems, symptoms, root causes, and verified resolutions
- **[Web-Based Troubleshooting Workflow](web-troubleshooting.md)** - Investigate and track cluster issues on GitHub
- **[Coder HelmRelease Timeout](coder-helmrelease-timeout.md)** - Specific investigation and resolution for memory-constrained upgrades

## Quick Links

### Creating Issues
- **New Issue**: https://github.com/alecsg77/elysium/issues/new/choose
- **Templates**: Bug Report, Troubleshooting Request, Feature Request

### Using local agents
- Start with `/AGENTS.md`
- Use `/.agents/skills/troubleshoot-flux/SKILL.md` as the portable troubleshooting workflow

## Issue Categories

See [Known Issues](known-issues.md) for:
- Flux CD issues (HelmRelease timeouts, variable substitution, Git sync)
- Kubernetes issues (Pod crashes, ImagePull errors, resource constraints)
- Helm installation failures
- Storage and PVC issues
- Application-specific problems

## Diagnostic Process

Collect evidence in five steps.
1. **Health Check** - System status
2. **Resource Status** - Kubernetes/Flux conditions
3. **Logs** - Error extraction
4. **Events** - Chronological timeline
5. **Configuration** - Manifests and variables

See [Web-Based Workflow](web-troubleshooting.md) for complete details.
