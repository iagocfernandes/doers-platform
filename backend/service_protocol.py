"""Version and operation names for the control broker's Unix protocol."""

CONTROL_PROTOCOL = 1

CONTROL_WRITE_OPERATIONS = frozenset({
    'mutate', 'memory_mutate', 'memory_add', 'memory_remove',
    'routine_create', 'routine_remove', 'routine_run', 'process_activation', 'learning_action', 'rule_action',
    'profiles_create', 'profiles_patch', 'profiles_visibility',
})

CONTROL_OPERATIONS = CONTROL_WRITE_OPERATIONS | {
    'service_info', 'snapshot', 'routine_runs', 'memory', 'processes', 'runtime', 'office', 'learnings', 'learning_detail',
    'rules', 'rule_detail',
    'profiles_list', 'profiles_runtime', 'profiles_integration_registry',
    'profiles_provider_registry', 'profiles_run_model',
}
