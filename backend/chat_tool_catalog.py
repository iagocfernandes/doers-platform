"""Hermes tool schemas for the implemented Communication read operations."""

PAGE = {'cursor': {'type': 'string'}, 'limit': {'type': 'integer', 'minimum': 1, 'maximum': 100}}


def schema(properties, required=()):
    return {'type': 'object', 'properties': properties, 'required': list(required), 'additionalProperties': False}


DESCRIPTORS = {
    'doers_chat_list_channels': ('communication', 'Listar conversas',
        'Lista canais e conversas autorizadas na ferramenta de Comunicação escolhida pela organização.', schema(PAGE)),
    'doers_chat_read_messages': ('communication', 'Ler mensagens',
        'Lê uma janela de mensagens autorizadas de um canal ou thread.',
        schema({**PAGE, 'channel_id': {'type': 'string'}, 'thread_id': {'type': 'string'}}, ('channel_id',))),
    'doers_chat_query': ('communication', 'Consultar Comunicação',
        'Consulta membros, contexto ou eventos autorizados. Preserva as revisões retornadas para futuras operações.',
        schema({'operation': {'type': 'string', 'enum': ['members.list', 'context.get', 'events.list']},
                'target': schema({'conversation_id': {'type': 'string'}}),
                'params': schema(PAGE)}, ('operation',))),
}
