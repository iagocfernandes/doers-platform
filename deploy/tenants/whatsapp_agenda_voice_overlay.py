"""Enable local STT for authorized native WhatsApp agenda pilot voice notes."""

import argparse
from pathlib import Path

from whatsapp_access_overlay import replace_once


ADMISSION = '''        """Build a MessageEvent from bridge message data, downloading images to cache."""
        if __import__("os").environ.get("DOERS_WHATSAPP_ACCESS_MANAGED") == "1":'''
ADMISSION_WITH_PILOT = ADMISSION.replace('\n        if', '\n        agenda_pilot = False\n        if', 1)
PERMISSION = '''            data = dict(data, senderName=permission.get("first_name") or "")'''
PERMISSION_WITH_PILOT = PERMISSION + '''
            agenda_pilot = permission.get("agenda_pilot") is True'''
MEDIA = '''            cached_urls, media_types = await self._collect_bridge_media(data, msg_type)'''
MEDIA_WITH_PILOT = '''            if (agenda_pilot and msg_type == MessageType.VOICE and data.get("mediaType") == "ptt"
                    and data.get("nativeType") in ("audioMessage", "pttMessage")
                    and source.chat_type == "dm" and source.profile in (None, "", "default")
                    and not source.is_bot and not getattr(source, "profile_route_rejected", False)
                    and source.chat_id == source.user_id == data.get("chatId") == data.get("senderId")):
                from backend.whatsapp_voice import prepare_agenda_voice
                data = await prepare_agenda_voice(self, data, _cache_dirs()[1])
                if data is None:
                    return None
                msg_type = MessageType.TEXT
''' + MEDIA

# Support both a fresh adapter and the previous overlay on an existing runtime image.
MEDIA_WITH_CONNECTION = MEDIA_WITH_PILOT.replace(
    'if (agenda_pilot and msg_type',
    'if ((agenda_pilot or connection_pilot) and msg_type',
).replace(
    'data = await prepare_agenda_voice(self, data, _cache_dirs()[1])',
    'data = await prepare_agenda_voice(self, data, _cache_dirs()[1],\n'
    '                    agenda_pilot=agenda_pilot, connection_pilot=connection_pilot)',
).replace('                msg_type = MessageType.TEXT',
          '                if not data.get("hasMedia"):\n                    msg_type = MessageType.TEXT')


def install(root):
    root = root.resolve(strict=True)
    path = root / 'plugins/platforms/whatsapp/adapter.py'
    if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root):
        raise ValueError('agenda_voice_requires_regular_adapter_source')
    original = source = path.read_text()
    for fresh, previous, updated, label in (
        (ADMISSION, ADMISSION_WITH_PILOT,
         ADMISSION_WITH_PILOT.replace('agenda_pilot = False', 'agenda_pilot = connection_pilot = False'), 'admission'),
        (PERMISSION, PERMISSION_WITH_PILOT,
         PERMISSION_WITH_PILOT + '\n            connection_pilot = permission.get("connection_pilot") is True', 'permission'),
        (MEDIA, MEDIA_WITH_PILOT, MEDIA_WITH_CONNECTION, 'media'),
    ):
        anchor = previous if previous in source else fresh
        source = replace_once(source, anchor, updated, 'agenda_voice_' + label)
    compile(source, str(path), 'exec')
    if source != original:
        path.write_text(source)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hermes-root', type=Path, default=Path('/opt/hermes'))
    install(parser.parse_args().hermes_root)
