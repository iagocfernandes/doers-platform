"""Read the existing Hermes store without importing mutating Hermes helpers.

Hermes v0.23.1's list_jobs calls load_jobs, which can repair/write the store.
This pilot deliberately reads only an allowlisted projection of jobs.json.
It never invokes the scheduler, reads credentials, or changes the agent.
"""
import json
import math
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

MAX_STORE_BYTES = 8 * 1024 * 1024
TERMINAL_ROUTINE_STATES = {'completed', 'cancelled'}
SCHEDULED_ROUTINE_STATES = {'scheduled', 'enabled', 'active'}
DELIVERY_LABELS = {
    'delivered': 'Envio registrado pelo Hermes',
    'failed': 'Falha ou resultado de envio incerto',
    'queued': 'Envio pendente',
    'unknown': 'Resultado de envio desconhecido',
    'not_configured': 'Destino não configurado',
    'suppressed': 'Envio não realizado',
    'suppressed_acked': 'Aviso de incidente suprimido',
    'unverified': 'Envio aceito sem confirmação',
}


class SourceError(Exception):
    def __init__(self, code, message):
        self.code = code
        self.message = message
        super().__init__(message)


def iso_date(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return parsed.isoformat() if parsed.tzinfo is not None else None
    except ValueError:
        return None


def text(value, limit=300):
    return value[:limit] if isinstance(value, str) else ''


def status_label(value):
    return {
        'ok': 'Concluída', 'success': 'Concluída', 'completed': 'Concluída',
        'delivery_failed': 'Concluída', 'delivery_queued': 'Concluída',
        'error': 'Erro', 'failed': 'Falhou', 'blocked_config': 'Configuração bloqueada',
        'claimed': 'Aguardando execução', 'running': 'Em execução', 'cancelled': 'Cancelada', 'missed': 'Não executada',
        'skipped': 'Ignorada',
    }.get(value, 'Sem resultado de execução registrado' if not value else 'Resultado da execução não confirmado')


def delivery_label(status):
    return DELIVERY_LABELS.get(status, 'Sem confirmação de entrega')


def schedule_display(schedule):
    kind = schedule.get('kind', 'unknown')
    expr = text(schedule.get('expr'))
    if kind == 'cron' and expr:
        if expr == '* * * * *':
            return 'A cada minuto'
        fields = expr.split()
        if len(fields) == 5:
            minute, hours, day, month, weekday = fields
            try:
                hour_list = [int(h) for h in hours.split(',')]
                minute_int = int(minute)
                valid = 0 <= minute_int <= 59 and all(0 <= h <= 23 for h in hour_list)
                if valid and day == month == '*':
                    days = {'*': 'Todos os dias', '1-5': 'Dias úteis', '1': 'Segundas-feiras',
                            '2': 'Terças-feiras', '3': 'Quartas-feiras', '4': 'Quintas-feiras',
                            '5': 'Sextas-feiras', '6': 'Sábados', '0': 'Domingos'}
                    if weekday in days:
                        return days[weekday] + ', às ' + ' e '.join(f'{h:02}:{minute_int:02}' for h in hour_list)
            except ValueError:
                pass
        return 'Cron: ' + expr
    return text(schedule.get('display')) or expr or {'interval': 'Intervalo', 'once': 'Uma vez'}.get(kind, 'Não informado')


class HermesReader:
    def __init__(self, home=None, display_timezone=None):
        self.home = Path(home or os.environ.get('DOERS_HERMES_HOME') or Path.home() / '.hermes').expanduser().resolve()
        self.timezone = display_timezone or os.environ.get('DOERS_DISPLAY_TIMEZONE', 'America/Sao_Paulo')
        ZoneInfo(self.timezone)  # Fail on invalid operator configuration.

    def _read_store(self):
        for attempt in range(3):
            try:
                # Do not follow a profile's cron directory or store symlink into
                # another profile; each component is opened relative to its parent.
                home_fd = os.open(self.home, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                try:
                    cron_fd = os.open('cron', os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=home_fd)
                    try:
                        store_fd = os.open('jobs.json', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=cron_fd)
                    finally:
                        os.close(cron_fd)
                finally:
                    os.close(home_fd)
                with os.fdopen(store_fd, 'rb') as stream:
                    before = os.fstat(stream.fileno())
                    import stat
                    if not stat.S_ISREG(before.st_mode):
                        raise ValueError('Store is not a regular file')
                    raw = stream.read(MAX_STORE_BYTES + 1)
                    after = os.fstat(stream.fileno())
                if len(raw) > MAX_STORE_BYTES:
                    raise SourceError('source_too_large', 'O cadastro de rotinas excedeu o limite de leitura do painel.')
                if (before.st_mtime_ns, before.st_size) != (after.st_mtime_ns, after.st_size):
                    raise ValueError('Store changed during read')
                data = json.loads(raw)
                jobs = data.get('jobs') if isinstance(data, dict) else data
                if not isinstance(jobs, list) or any(not isinstance(job, dict) for job in jobs):
                    raise ValueError('Unsupported jobs schema')
                ids = [job.get('id') for job in jobs]
                if any(not isinstance(i, str) or not i for i in ids) or len(ids) != len(set(ids)):
                    raise ValueError('Invalid or duplicate job IDs')
                return jobs, iso_date(data.get('updated_at')) if isinstance(data, dict) else None
            except FileNotFoundError:
                raise SourceError('source_not_found', 'O cadastro de rotinas deste perfil não foi encontrado no Hermes configurado.')
            except PermissionError:
                raise SourceError('source_forbidden', 'O painel não tem permissão para ler as rotinas do Hermes.')
            except (OSError, ValueError, UnicodeError):
                if attempt == 2:
                    raise SourceError('source_unavailable', 'Não foi possível ler as rotinas do Hermes. Tente atualizar novamente.')
                time.sleep(0.02)

    def _routine(self, job):
        schedule = job.get('schedule') if isinstance(job.get('schedule'), dict) else {}
        enabled = job.get('enabled', True)
        if not isinstance(enabled, bool):
            raise SourceError('source_schema', 'Uma rotina tem um estado incompatível com esta versão do painel.')
        raw_state = text(job.get('state'), 40)
        state = raw_state or ('scheduled' if enabled else 'paused')
        # Preserve contradictory flags as a warning; do not claim the job will run.
        pause_conflict = enabled and (raw_state == 'paused' or bool(job.get('paused_at')))
        terminal = raw_state in TERMINAL_ROUTINE_STATES
        if pause_conflict and not terminal and raw_state != 'error':
            state = 'inconsistent'
        elif not enabled and state in SCHEDULED_ROUTINE_STATES:
            state = 'paused'
        last_status = text(job.get('last_status'), 50) or None
        # These job-level signals do not confirm receipt and cannot be attributed to a ledger row.
        delivery_status = None
        if last_status == 'delivery_failed' or job.get('last_delivery_error'):
            delivery_status = 'failed'
        elif last_status == 'delivery_queued':
            delivery_status = 'queued'
        elif job.get('last_delivery_unverified'):
            delivery_status = 'unverified'
        needs_attention = bool(pause_conflict or (terminal and enabled) or raw_state == 'error' or
                               job.get('last_error') or delivery_status in ('failed', 'unverified') or
                               (last_status and last_status not in ('ok', 'success', 'completed', 'running',
                                                                    'skipped', 'delivery_queued')))
        skills = job.get('skills') or ([job['skill']] if isinstance(job.get('skill'), str) and job['skill'] else [])
        if not isinstance(skills, list):
            skills = []
        deliver = job.get('deliver')
        # Only publish channel type, never phone numbers, IDs, origins or message bodies.
        destination = deliver.split(':', 1)[0] if isinstance(deliver, str) else 'unknown'
        if destination not in ('local', 'origin', 'whatsapp', 'telegram', 'discord', 'slack', 'email'):
            destination = 'configured' if deliver else 'unknown'
        return {
            'id': text(job['id'], 120), 'name': text(job.get('name')) or 'Rotina sem nome',
            'enabled': enabled, 'state': state, 'source_state': raw_state or None,
            'schedule': {'kind': text(schedule.get('kind'), 30) or 'unknown',
                         'expression': text(schedule.get('expr')) or None,
                         'display': schedule_display(schedule),
                         'timezone': text(job.get('timezone') or schedule.get('timezone') or schedule.get('tz'), 80) or self.timezone},
            'next_run_at': iso_date(job.get('next_run_at')) if enabled and state in SCHEDULED_ROUTINE_STATES else None,
            'last_run_at': iso_date(job.get('last_run_at')),
            'last_status': last_status, 'status_label': status_label(last_status),
            'last_delivery_status': delivery_status, 'last_delivery_label': delivery_label(delivery_status),
            'needs_attention': needs_attention,
            'skills': [text(skill, 160) for skill in skills if isinstance(skill, str)],
            'execution_mode': 'script' if job.get('no_agent') else 'agent',
            'destination_kind': destination,
        }

    def routines(self, jobs):
        from backend.routine_history import read_history
        history = read_history(self.home, [job['id'] for job in jobs])
        result = []
        for job in jobs:
            item = self._routine(job)
            item['history'] = history[job['id']]
            item['needs_attention'] = item['needs_attention'] or any(
                incident['state'] in ('detected', 'alerted') for incident in item['history']['incidents'])
            result.append(item)
        return result

    def snapshot(self):
        jobs, updated_at = self._read_store()
        return {'source': 'hermes-local', 'read_only': True,
                'observed_at': datetime.now(timezone.utc).isoformat(),
                'source_updated_at': updated_at, 'agent_id': 'steve', 'timezone': self.timezone,
                'routines': self.routines(jobs)}

    def agents(self):
        snapshot = self.snapshot()
        routines = snapshot['routines']
        heartbeat = None
        observed = False
        try:
            raw = (self.home / 'cron' / 'ticker_heartbeat').read_text()[:100].split()[0]
            stamp = float(raw)
            if math.isfinite(stamp) and 0 <= time.time() - stamp:
                heartbeat = datetime.fromtimestamp(stamp, timezone.utc).isoformat()
                observed = time.time() - stamp < 120
        except (OSError, ValueError, IndexError, OverflowError):
            pass
        return {key: snapshot[key] for key in ('source', 'read_only', 'observed_at')} | {
            'agents': [{'id': 'steve', 'name': 'Steve', 'workspace': 'Doers', 'profile': 'default',
                        'runtime_status': 'observed' if observed else 'unknown',
                        'runtime_label': 'Agendador com sinal recente' if observed else 'Agendador sem sinal recente',
                        'scheduler_last_seen_at': heartbeat,
                        'routines_total': len(routines),
                        'routines_enabled': sum(r['enabled'] for r in routines),
                        'routines_paused': sum(r['state'] == 'paused' for r in routines),
                        'routines_attention': sum(r['needs_attention'] for r in routines)}]}
