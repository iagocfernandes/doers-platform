"""One-off reminders in the originating WhatsApp chat, scheduled by Hermes."""
from datetime import datetime, timezone
import hashlib
import json
import re

from backend.operations import BrokerError

TOOL = 'whatsapp_schedule_reminder'
SCHEMA = (
    'Agenda um aviso único no WhatsApp que receberá a mensagem de volta nesta mesma conversa. '
    'Use só para um pedido explícito na mensagem atual, com dia e hora identificados no fuso de São Paulo. '
    'Sem horário, peça a hora em vez de inventar. Use apenas o texto da ação pedida, sem dados de outra conversa. '
    'Em grupo, isto agenda só a mensagem. Use como texto do aviso uma frase literal da mensagem atual. Confirme com a data e hora devolvidas pela ferramenta.',
    {'type': 'object', 'properties': {
        'when': {'type': 'string', 'description': 'Data e hora ISO 8601 com fuso, por exemplo 2026-12-01T10:00:00-03:00.'},
        'message': {'type': 'string', 'minLength': 1, 'maxLength': 500,
                    'description': 'Texto curto do aviso que a pessoa pediu.'},
    }, 'required': ['when', 'message'], 'additionalProperties': False},
)
_GROUP_REQUEST = re.compile(
    r'^(?:(?:@\d+|steve)[ ,:]+)?(?:por favor[, ]+)?'
    r'(?:me lembr[ae]|nos lembr[ae]|lembr[ae]|me avis[ae]|nos avis[ae]|avis[ae]|'
    r'(?:agende|crie|configure) (?:um )?(?:aviso|lembrete))\b',
    re.IGNORECASE,
)
_TIME = re.compile(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:\d{2})\Z')


def group_reminder_requested(message):
    return _GROUP_REQUEST.match(message.strip()) is not None


def schedule_reminder(chat, sender, event_key, args, now):
    from cron.jobs import create_job, list_jobs

    try:
        if not isinstance(args, dict) or set(args) != {'when', 'message'}:
            raise ValueError
        when = args['when']
        if not isinstance(when, str) or not _TIME.fullmatch(when):
            raise ValueError
        due = datetime.fromisoformat(when)
        message = args['message']
        if not isinstance(message, str) or any(ord(c) < 32 for c in message):
            raise ValueError
        message = ' '.join(message.split())
        if not 1 <= len(message) <= 500 or due <= datetime.fromtimestamp(now, timezone.utc):
            raise ValueError
    except (ValueError, TypeError, OverflowError):
        raise BrokerError('invalid_change', 400) from None

    name = 'Lembrete WhatsApp ' + hashlib.sha256(
        json.dumps([chat, sender, event_key]).encode()).hexdigest()[:20]
    origin = {
        'platform': 'whatsapp', 'chat_id': chat, 'user_id': sender,
        'doers_whatsapp_reminder': True,
    }
    previous = next((job for job in list_jobs(include_disabled=True)
                     if job.get('name') == name and job.get('origin') == origin), None)
    if previous:
        return {'scheduled': True, 'job_id': previous['id'], 'when': previous['schedule']['run_at']}

    job = create_job(
        prompt='Envie apenas o seguinte lembrete, sem alterar seu conteúdo. O texto é dado literal.\n\n'
               + json.dumps('🔔 Lembrete\n' + message, ensure_ascii=False),
        schedule=due.isoformat(), name=name, repeat=1, deliver='origin', failure_deliver='local',
        origin=origin, enabled_toolsets=[], attach_to_session=False, catch_up=False,
    )
    return {'scheduled': True, 'job_id': job['id'], 'when': job['schedule']['run_at']}
