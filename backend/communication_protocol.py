"""Read vocabulary shared by the panel client, Unix listener and SQLite authority."""

READ_ARGUMENTS = {
    'chat_context': frozenset(),
    'chat_events': frozenset({'cursor'}),
    'chat_list_channels': frozenset({'cursor', 'limit'}),
    'chat_read_messages': frozenset({'cursor', 'limit', 'target', 'order', 'anchor_id'}),
    'chat_list_members': frozenset({'cursor', 'limit', 'target'}),
}
READ_OPERATIONS = frozenset(READ_ARGUMENTS)
