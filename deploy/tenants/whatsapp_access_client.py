"""Managed WhatsApp ingress: bounded metadata/text RPC, never a Hermes turn.

The socket peer fixes organization, binding and profile. No identity, URL, file
path, native metadata or quoted text from a bridge event can select authority.
"""
from __future__ import annotations

import asyncio
import json
import os
import re

SOCKET_PATH = "/tenant/sockets/access/gateway.sock"
MAX_FRAME = 131072
_ID = re.compile(r"^[A-Za-z0-9._:@+\-]{1,200}$")


def managed() -> bool:
    return os.environ.get("DOERS_WHATSAPP_ACCESS_MANAGED") == "1"


def _identifier(value):
    return value if isinstance(value, str) and _ID.fullmatch(value) else ""


def _ids(value):
    return list(dict.fromkeys(_identifier(item) for item in value if _identifier(item)))[:32] if isinstance(value, list) else []


def bridge_event(data):
    """Whitelist only transport-authenticated IDs and current message text.

    A textual @ID, slash command, quoted body, path or native trigger flag does
    not become addressing evidence. Media is flagged but never loaded here.
    """
    if not isinstance(data, dict):
        raise ValueError("invalid_whatsapp_event")
    message_id = _identifier(data.get("messageId"))
    sender_id = _identifier(data.get("senderId"))
    chat_id = _identifier(data.get("chatId"))
    if not all((message_id, sender_id, chat_id)):
        raise ValueError("invalid_whatsapp_identity")
    bot_ids = _ids(data.get("botIds"))
    quoted_participant = _identifier(data.get("quotedParticipant"))
    receipt = data.get("readReceiptKey")
    from_me = data.get("fromMe") is True or data.get("fromOwner") is True or (isinstance(receipt, dict) and receipt.get("fromMe") is True)
    text = data.get("body")
    event = {
        "message_id": message_id, "sender_id": sender_id, "chat_id": chat_id,
        "text": text[:16000] if isinstance(text, str) else "",
        "mentioned_ids": _ids(data.get("mentionedIds")), "bot_ids": bot_ids,
        "reply_to_bot": data.get("hasQuotedMessage") is True and bool(quoted_participant) and quoted_participant in bot_ids,
        "from_me": from_me, "is_group": data.get("isGroup") is True,
        "group_name": str(data.get("chatName") or "")[:120] if data.get("isGroup") is True else "",
        "has_media": data.get("hasMedia") is True,
    }
    if data.get("voiceNote") is True and event["has_media"]:
        event["voice_note"] = True
    if data.get("attachment") is True and event["has_media"]:
        event["attachment"] = True
    return event


async def submit_bridge_event(data):
    """Await quick durable acceptance, never inference. All failures drop input."""
    writer = None
    try:
        event = bridge_event(data)
        frame = json.dumps({"operation": "whatsapp_event", "event": event}, ensure_ascii=False).encode() + b"\n"
        if len(frame) > MAX_FRAME:
            return False
        async with asyncio.timeout(1.5):
            reader, writer = await asyncio.open_unix_connection(SOCKET_PATH, limit=MAX_FRAME)
            writer.write(frame)
            await writer.drain()
            raw = await reader.readline()
            if not raw.endswith(b"\n") or len(raw) > MAX_FRAME:
                return False
            response = json.loads(raw)
            return isinstance(response, dict) and not response.get("error") and response.get("data", {}).get("accepted") is True
    except (Exception,):
        return False
    finally:
        if writer is not None:
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass


def _readiness_heartbeat():
    # A daemon has no delivery powers. It advertises only installed boundary v1.
    import socket
    import threading
    import time
    def run():
        while managed():
            try:
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as peer:
                    peer.settimeout(1.5)
                    peer.connect(SOCKET_PATH)
                    peer.sendall(json.dumps({"operation":"whatsapp_runtime_ready","surface":"python","version":1}).encode() + b"\n")
                    peer.recv(4096)
            except Exception:
                pass
            time.sleep(20)
    if managed():
        threading.Thread(target=run, name="doers-whatsapp-boundary-ready", daemon=True).start()


_readiness_heartbeat()
