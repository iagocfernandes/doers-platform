"""Invoke the installed offline transcriber without the broker's credentials."""
import asyncio
import logging
import os
from pathlib import Path
import re
import stat
import subprocess
import time


MAX_AUDIO_BYTES = 1024 * 1024
VOICE_RETRY_TEXT = 'Pode reenviar o pedido por texto? Não consegui transcrever o áudio.'
logger = logging.getLogger(__name__)


def transcribe(audio):
    try:
        result = subprocess.run(
            ['/usr/bin/python3', '/opt/platform/deploy/tenants/whatsapp_voice_stt.py'],
            input=audio, capture_output=True, timeout=35,
            env={
                'PATH': '/usr/bin:/bin',
                'LC_ALL': 'C.UTF-8',
                'PYTHONPATH': '/opt/doers-voice/dependencies',
                'PYTHONDONTWRITEBYTECODE': '1',
                'HF_HUB_OFFLINE': '1',
            },
        )
        if result.returncode == 0 and len(result.stdout) <= 48000:
            return result.stdout.decode('utf-8').strip()
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        pass
    return ''


def transcribe_cached_voice(path, audio_cache):
    """Read one Ogg voice note written by the local Baileys bridge."""
    if not isinstance(path, str) or not path:
        return ''
    candidate = Path(path)
    directory = Path(audio_cache)
    if (not candidate.is_absolute() or candidate.parent != directory
            or not re.fullmatch(r'aud_[0-9a-f]{12}\.ogg', candidate.name)):
        return ''
    try:
        directory_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fd = os.open(candidate.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory_fd)
            with os.fdopen(fd, 'rb') as file:
                info = os.fstat(file.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 0 < info.st_size <= MAX_AUDIO_BYTES:
                    return ''
                audio = file.read(MAX_AUDIO_BYTES + 1)
        finally:
            os.close(directory_fd)
    except (OSError, ValueError):
        return ''
    if len(audio) > MAX_AUDIO_BYTES or not audio.startswith(b'OggS'):
        return ''
    return transcribe(audio)


async def prepare_agenda_voice(adapter, data, audio_cache, *, agenda_pilot=True, connection_pilot=False):
    """Route a trusted private voice note using one local transcription."""
    from backend.whatsapp_native_private import delivery_route, request

    start = time.monotonic()
    paths = data.get('mediaUrls')
    transcript = ''
    if isinstance(paths, list) and len(paths) == 1:
        transcript = await asyncio.to_thread(transcribe_cached_voice, paths[0], audio_cache)
    logger.info('whatsapp_agenda_voice origin=whatsapp_native_ptt success=%s elapsed_ms=%d',
                bool(transcript), (time.monotonic() - start) * 1000)
    if transcript and connection_pilot:
        decision = await asyncio.to_thread(request, 'connection_event', data['chatId'], data['senderId'],
                                           message_id=data['messageId'], text=transcript)
        if decision.get('handled') is True:
            return None
        if decision.get('handled') is not False:
            from backend.whatsapp_oauth import (
                direct_request, parse_oauth_provider_reply, voice_connection_needs_clarification,
            )
            intent = direct_request(transcript)
            if ((intent and intent[0] in ('link', 'add')) or parse_oauth_provider_reply(transcript)
                    or voice_connection_needs_clarification(transcript)):
                with delivery_route(data):
                    await adapter.send(data['chatId'], 'Não consegui confirmar o pedido de conexão. '
                                       'Consulte o status antes de repetir.', reply_to=data.get('messageId'))
                return None
    if not agenda_pilot:
        return data
    if not transcript:
        with delivery_route(data):
            delivery = await adapter.send(data['chatId'], VOICE_RETRY_TEXT, reply_to=data.get('messageId'))
        if not delivery.success:
            logger.warning('whatsapp_agenda_voice retry_message_delivery_failed')
        return None
    return dict(data, body=transcript, hasMedia=False, mediaType='', mediaUrls=[], mime='',
                quotedMediaUrls=[], quotedMediaType='')
