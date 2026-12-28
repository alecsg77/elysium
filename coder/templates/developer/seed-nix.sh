#!/bin/sh
set -eu

# Nix requires a home owned by the init UID, which has no passwd entry.
HOME=$(mktemp -d)
export HOME

# Only the read-only, digest-pinned image supplies these unsigned store paths.
# Use a local destination, with no network substituters or workspace credentials.
binary=$(readlink -f "$(command -v nix)")
package=${binary%/bin/nix}
nix --extra-experimental-features 'nix-command read-only-local-store' copy \
  --store 'local?read-only=true' --offline --no-check-sigs --to /seed "$package"

# Keep the CLI alive across garbage collection and switch only after a successful copy.
ln -sfnT "$package" /seed/nix/var/nix/gcroots/workspace-cli

# Keep Docker 29 on the classic storage driver inside Sysbox only.
if [ -d /config ]; then
  printf '%s\n' '{"features":{"containerd-snapshotter":false}}' > /config/daemon.json
fi
