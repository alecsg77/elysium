#!/bin/sh
set -eu
umask 077

credentials=/var/run/paperclip-coder
state=/paperclip/.coder-oauth
mkdir -p "$state"
CODER_SESSION_TOKEN="$(flock -w 8 "$state/refresh.lock" node /etc/ssh/ssh_config.d/coder-oauth.cjs "$credentials" "$state")"
export CODER_SESSION_TOKEN
exec /opt/paperclip-coder/coder --url "$(cat "$credentials/url")" \
  ssh --stdio --disable-autostart --wait=no "$(cat "$credentials/workspace")"
