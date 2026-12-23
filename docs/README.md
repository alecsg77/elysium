# Elysium Documentation

Centralized documentation for the Elysium GitOps-managed Kubernetes homelab. Use the topic indexes below.

Elysium is primarily a learning and experimentation lab. Production practices
are welcome when they help exercise a technology, but production-grade
availability, durability, and security are not blanket requirements. Prefer
simple, maintainable, upstream-supported solutions and make optional hardening
proportional to the homelab risk and operational cost. Component requirements,
public-repository secret safety, and explicitly accepted project constraints
remain mandatory.

For AI coding agents, `AGENTS.md` at the repository root is the portable entry point. Claude Code can bootstrap from `/CLAUDE.md`.

## Topics
- **[Architecture](architecture/README.md)** - Cluster topology, network design, storage architecture, and security boundaries
- **[Standards](standards/README.md)** - Repository structure, coding standards, and best practices
  - **[Repository Structure](standards/repository-structure.md)** - Authoritative guide to monorepo organization
  - **[Infrastructure Organization](standards/infrastructure-organization.md)** - Controller/config ownership and cluster parameter wrappers
  - **[GitOps validation](standards/validation.md)** - Review rendered resources and plan rollout checks
- **[Security](security/README.md)** - Secret management, RBAC policies, and incident response
- **[Runbooks](runbooks/README.md)** - Operational procedures and step-by-step guides
  - **[Issue resolution](runbooks/issue-resolution.md)** - Diagnose, plan, verify and escalate an incident
  - **[Adding Applications](runbooks/add-application.md)** - Complete workflow for deploying apps
  - **[Adding Infrastructure Components](runbooks/add-infrastructure-component.md)** - Platform controller/config workflow
  - **[Resource Optimization](runbooks/resource-optimization.md)** - Optimizing cluster resources
  - **[Flux Web UI with tsidp OIDC](runbooks/flux-web-ui.md)** - Private-domain authenticated Flux dashboard and read-only RBAC
  - **[Flux Operator Migration](runbooks/flux-operator-migration.md)** - Staged migration from the generated Flux bootstrap
  - **[Gitless ResourceSet Image Automation](runbooks/resourceset-image-automation.md)** - Gitless workload image updates and rollback controls
  - **[Cluster Maintenance](runbooks/cluster-maintenance.md)** - GitOps versus direct operations, authorization, and temporary-resource cleanup
  - **[Overseerr to Seerr Migration](runbooks/seerr-migration.md)** - Backup prerequisite, cutover checks, and rollback
  - **[Destructive GitOps Changes](runbooks/destructive-gitops-change.md)** - Two-PR deletion protection, backup evidence, and rollback
  - **[Backup, Restore, and Out-of-Band Recovery](runbooks/backup-and-restore.md)** - Recovery contract and restore-drill requirements
  - **[GitHub Merge-Control Break-Glass](runbooks/github-break-glass.md)** - Required-gate recovery without direct pushes

- **[Troubleshooting](troubleshooting/README.md)** - Diagnostic workflows, known issues, and solutions
- **[Container Images](../images/README.md)** - Project image catalog, builds, publication, and updates

## Conventions
- General project documentation lives under `/docs`
- Code-adjacent documentation (apps, infrastructure, monitoring, templates, functions, scripts) stays alongside sources
- Keep examples minimal; link to code files in their source folders
- Use relative links within `/docs` for general docs
