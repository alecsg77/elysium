# Direct Hermes notifications

This optional profile plugin exposes `notify_user` to API sessions. It calls
the registered Hermes Mobile push sender with the current profile's pairing.
The connector controls destinations and notification preferences. Enable
**Automations & Deliveries** on the receiving device.

Install this directory as `plugins/notify-user` in the intended Hermes profile.
Keep the official mobile connector enabled. Add `notify-user` to the existing
`plugins.enabled` and `platform_toolsets.api_server` lists and reload the
profile's plugins. Enable it only for agents trusted to send notifications.
No scheduler, remote shell or additional credentials are required.

For an authorized delivery, supply a short lock-screen-safe `message` and a
stable `event_key` such as `release-42-completed`. Keep the same key across
retries. Only a positive `sent` count confirms relay dispatch. Device receipt
is unknown. Report delivery separately from the work outcome.

Each profile reserves a hashed key under `plugin-data/notify-user` before
sending. A file containing a count records confirmed dispatch. An empty file
means the outcome is unknown, including interruption or notification filtering.
Concurrent calls and replays never send again while the file exists. Receipts
persist until removed. Use a new key only for a separately authorized resend.
The connector may keep its own delivery history.

Run offline tests with `python3 -B -m unittest discover -s hermes/plugins/notify-user`.
