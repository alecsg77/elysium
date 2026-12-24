#!/bin/bash
set -u

cdp() {
  /usr/bin/curl -qfs --noproxy '*' --max-time 2 "http://127.0.0.1:9222/json/$1"
}

# Closing the last tab flushes recent cookies. CDP can disappear during
# shutdown, so keep waiting for the profile lock even if a request fails.
deadline=$((SECONDS + 25))
while IFS= read -r id; do
  (( SECONDS < deadline )) || break
  [[ $id =~ ^[[:xdigit:]]+$ ]] || continue
  cdp "close/$id" >/dev/null || true
done < <(cdp list | /usr/bin/jq -r '.[] | select(.type == "page") | .id | strings')

while [[ -L /config/browser-profile/SingletonLock ]] && (( SECONDS < deadline )); do
  sleep 0.25
done
