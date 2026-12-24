#!/bin/sh
# s6 restarts the service when sleep exits. Keep the token out of stdout.
exec /command/s6-setuidgid hermes /bin/sh -c '
  if [ -s /etc/hermes-coder/coder-client-id ] && [ -s /var/run/hermes-coder/client-secret ]; then
    /opt/coder-client/coder-browser renew || echo "Coder OAuth renewal failed" >&2
  fi
  exec /bin/sleep 21600
'
