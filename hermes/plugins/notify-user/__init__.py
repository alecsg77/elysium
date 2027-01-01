"""Profile-scoped, at-most-once mobile deliveries via the Hermes push platform."""
import hashlib
import json
from pathlib import Path
import re


async def deliver(home, sender, key, message):
    if not isinstance(key, str) or not re.fullmatch(r"[a-zA-Z0-9._:-]{1,160}", key):
        return {"error": "Invalid event key"}
    if not isinstance(message, str) or not 1 <= len(message.strip()) <= 400:
        return {"error": "Supply a short nonempty summary (max 400 characters)"}
    if sender is None:
        return {"error": "Push connector unavailable"}

    directory = Path(home) / "plugin-data" / "notify-user"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    receipt = directory / hashlib.sha256(key.encode()).hexdigest()
    # Claim before sending. On crash or timeout the relay may already have sent it.
    try:
        receipt.touch(mode=0o600, exist_ok=False)
    except FileExistsError:
        count = receipt.read_text().strip()
        return {"duplicate": True, "status": "sent" if count else "unconfirmed",
                "sent": int(count) if count else 0}

    try:
        response = await sender(None, "device", message.strip())
        evidence = response.get("raw_response") or {}
        count = evidence.get("sent")
        if (response.get("success") and evidence.get("status") == "sent"
                and type(count) is int and count > 0):
            receipt.write_text(str(count))
            return {"status": "sent", "sent": count}
    except Exception:
        # The connector's exception or raw relay response can contain private data.
        pass
    return {"status": "unconfirmed", "sent": 0}


async def notify_user(args):
    from gateway.platform_registry import platform_registry
    from hermes_constants import get_hermes_home

    entry = platform_registry.get("push")
    result = await deliver(get_hermes_home(), getattr(entry, "standalone_sender_fn", None),
                           args.get("event_key"), args.get("message"))
    return json.dumps(result)


def register(ctx):
    schema = {
        "name": "notify_user",
        "description": ("Send an explicitly requested short summary to this profile's paired devices. "
                        "Use a stable event key across retries. Never include secrets or raw logs. "
                        "Only sent > 0 confirms relay dispatch. Never retry under another key."),
        "parameters": {
            "type": "object", "additionalProperties": False,
            "properties": {
                "event_key": {"type": "string", "description": "Stable event ID, e.g. release-42-completed"},
                "message": {"type": "string", "description": "Lock-screen safe, up to 400 characters"},
            },
            "required": ["event_key", "message"],
        },
    }
    ctx.register_tool(name="notify_user", toolset="notify-user", schema=schema,
                      handler=notify_user, is_async=True, strict_args=True,
                      default_platforms=("api_server",))
