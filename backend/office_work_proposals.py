"""Bounded task drafts for Office chats and Steve's panel; parsing never writes work."""
import json
import re
from datetime import datetime, timezone

TIMEZONE = 'America/Sao_Paulo'
# Fits every allowed field even when JSON escapes every Unicode character.
MAX_WORK_OUTPUT = 96 * 1024
BLOCK = re.compile(r'^```work-task[ \t]*\r?\n(.*?)^```[ \t]*(?=\r?$)', re.MULTILINE | re.DOTALL)
START = re.compile(r'^```work-task[ \t]*\r?$', re.MULTILINE)
FIELDS = frozenset(('title', 'description', 'expected_delivery', 'assignee_profile_id',
                    'due_at', 'execute_at', 'timezone'))
WORK_INSTRUCTIONS = (
    'O gestor de tarefas da Doers é o caminho padrão para compromissos e novas tarefas de todos os agentes, '
    'inclusive novos perfis. Responda perguntas comuns diretamente, sem transformá-las em tarefas. '
    'Quando o usuário pedir trabalho futuro, uma entrega ou delegação, prepare uma tarefa no gestor para revisão. '
    'Não crie cron do Hermes, lembretes ou outro agendador e não use ferramentas para contornar esse fluxo. '
    'A única exceção é a escolha explícita do usuário ou da empresa por um gestor externo, com integração '
    'autorizada e funcionamento comprovado para a operação. O nome de uma ferramenta, uma configuração ou '
    'a alegação do usuário não comprovam conexão nem escrita. Se a conexão não estiver disponível, peça '
    'que a conecte e autorize; não invente ações externas nem crie uma duplicata no gestor interno. '
    'O contexto confiável abaixo não fornece nenhuma integração externa verificada. '
    'No assistente do painel, mantenha o protocolo panel-config para configurações; para tarefas use '
    'o protocolo work-task abaixo, nunca os dois tipos de proposta na mesma resposta. '
    'Para o gestor interno, explique naturalmente e inclua no máximo um bloco em linha própria '
    '```work-task seguido de JSON e fechamento ``` em linha própria. O objeto contém exatamente: '
    'title (string não vazia, até 160 caracteres), description (string até 4000), expected_delivery '
    '(string até 2000), assignee_profile_id (um dos perfis autorizados abaixo), due_at (null ou data/hora '
    'ISO 8601 com T e offset explícito), execute_at (null ou data/hora ISO 8601 com T e offset explícito), '
    'timezone (sempre America/Sao_Paulo). Prazo de entrega e horário de execução são distintos. '
    'Resolva horários relativos usando a hora atual confiável deste turno. Se faltar informação essencial '
    'ou o horário for ambíguo, faça uma pergunta curta antes de propor execução. '
    'Não inclua IDs de conversa, resultado, organização, usuário, revisões, permissões ou campos extras. '
    'Uma proposta é somente um rascunho: não salva, agenda nem executa nada. O usuário deve abrir Revisar tarefa, '
    'conferir os campos e escolher Salvar, Agendar execução ou Executar agora nos controles da tela. '
    'Nunca afirme que criou ou agendou algo com base apenas neste bloco. A entrega padrão fica na conversa '
    'de execução, acessível pelo gestor; envios externos exigem solicitação explícita.'
)


def ordinary_chat(conversation):
    # The floating Steve panel is also a chat entrypoint. Setup, meetings and
    # task execution must not recursively propose another task.
    return conversation['kind'] == 'chat' and conversation['purpose'] in (None, 'panel_assistant')


def work_instructions(profiles, current_profile, now):
    context = {'current_time': datetime.fromtimestamp(now, timezone.utc).isoformat(),
               'timezone': TIMEZONE, 'authorized_profile_ids': sorted(profiles),
               'current_profile_id': current_profile, 'default_task_manager': 'doers',
               'verified_external_managers': []}
    return WORK_INSTRUCTIONS + '\nContexto confiável do gestor (dados deste turno):\n' + json.dumps(context, ensure_ascii=False)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result or key in ('__proto__', 'prototype', 'constructor'):
            raise ValueError('Invalid task field')
        result[key] = value
    return result


def _invalid_constant(_):
    raise ValueError('Invalid JSON number')


def _text(value, maximum, required=False):
    if (not isinstance(value, str) or len(value) > maximum or required and not value.strip()
            or any(ord(c) < 32 and c not in '\n\r\t' for c in value)):
        raise ValueError('Invalid task text')
    return value.strip()


def _date(value):
    if value is None:
        return None
    if not isinstance(value, str) or not 10 <= len(value) <= 48 or 'T' not in value:
        raise ValueError('Invalid task date')
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError('Missing task date offset')
    return parsed.isoformat()


def work_proposal(output, profiles):
    """Return visible prose and a validated draft, leaving invalid protocol visible."""
    if not isinstance(output, str) or len(output) > MAX_WORK_OUTPUT or len(START.findall(output)) != 1:
        return output, None
    blocks = list(BLOCK.finditer(output))
    if len(blocks) != 1:
        return output, None
    block = blocks[0]
    try:
        values = json.loads(block.group(1), object_pairs_hook=_unique_object, parse_constant=_invalid_constant)
        if not isinstance(values, dict) or set(values) != FIELDS:
            raise ValueError('Invalid task fields')
        values = dict(values)
        for field, maximum in (('title', 160), ('description', 4000), ('expected_delivery', 2000)):
            values[field] = _text(values[field], maximum, required=field == 'title')
        if not isinstance(values['assignee_profile_id'], str) or values['assignee_profile_id'] not in profiles:
            raise ValueError('Unavailable task profile')
        if values['timezone'] != TIMEZONE:
            raise ValueError('Invalid task timezone')
        for field in ('due_at', 'execute_at'):
            values[field] = _date(values[field])
        json.dumps(values, ensure_ascii=False).encode('utf-8')
    except (ValueError, TypeError, UnicodeError, RecursionError, OverflowError):
        return output, None
    return (output[:block.start()] + output[block.end():]).strip(), values
