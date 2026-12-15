#!/bin/sh
set -eu
umask 077

credentials=/var/run/paperclip-coder
settings=/etc/paperclip/coder
state=/paperclip/.coder-oauth

case "${1:-}" in
  paperclip-coder-workspace)
    workspace="$(cat "$credentials/workspace")"
    ;;
  coder-workspace.*)
    target="${1#coder-workspace.}"
    case "$target" in
      *[!a-z0-9.-]*) target="" ;;
    esac
    if ! printf '%s\n' "$target" | LC_ALL=C grep -Eq '^[a-z0-9][a-z0-9-]*(\.[a-z0-9][a-z0-9-]*)?$'; then
      printf '%s\n' 'Invalid Coder workspace alias' >&2
      exit 2
    fi
    # Coder accepts workspace or owner/workspace.
    workspace="$(printf '%s' "$target" | tr . /)"
    ;;
  *)
    printf '%s\n' 'Invalid Coder workspace alias' >&2
    exit 2
    ;;
esac

mkdir -p "$state"
CODER_SESSION_TOKEN="$(flock -w 8 "$state/refresh.lock" node /etc/ssh/ssh_config.d/coder-oauth.cjs "$credentials" "$state" "$settings")"
export CODER_SESSION_TOKEN
exec /opt/paperclip-coder/coder --url "$(cat "$settings/url")" \
  ssh --stdio --disable-autostart --wait=no "$workspace"
