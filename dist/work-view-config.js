const priorities = ['low', 'normal', 'high', 'urgent'];

export const viewLayouts = [
  ['table', 'Tabela'],
  ['list', 'Lista'],
  ['board', 'Quadro'],
  ['calendar', 'Calendário'],
];

export const taskColumns = [
  ['title', 'Tarefa'],
  ['project_id', 'Projeto'],
  ['assignee_profile_id', 'Responsável'],
  ['status', 'Situação'],
  ['priority', 'Prioridade'],
  ['due_at', 'Prazo'],
  ['execute_at', 'Execução'],
];

export function defaultViewConfig() {
  return {filters: [], sort: [], group_by: 'status', visible_properties: [], calendar_date_field: 'due_at'};
}

export function normalizeViewConfig(config = {}) {
  const {filters, sort} = config;
  return {
    ...defaultViewConfig(),
    ...config,
    filters: Array.isArray(filters) ? [...filters] : Object.entries(filters || {}).map(([field, value]) => ({field, operator: 'equals', value})),
    sort: Array.isArray(sort) ? [...sort] : typeof sort === 'string' ? (sort ? [{field: sort, direction: 'asc'}] : []) : sort ? [sort] : [],
  };
}

export function visibleTaskColumns(config, properties) {
  const selected = config.visible_properties || [];
  const available = [...taskColumns, ...properties.map(property => [property.id, property.name])];
  const ids = selected.includes('title') ? selected : [...taskColumns.map(([key]) => key), ...selected];
  return [...new Set(ids)].map(id => available.find(([key]) => key === id)).filter(Boolean);
}

export function viewValue(task, field) {
  return field === 'execute_at' ? (task.execution?.execute_at ?? task.execute_at) : task[field] ?? task.property_values?.[field];
}

function comparable(value) {
  return Array.isArray(value) ? value.map(comparable).join(',') : String(value ?? '');
}

export function matchesViewRule(task, rule, humanId, quickMatch) {
  let {field, value: expected} = rule;
  if (field === 'quick_view') return quickMatch(task, expected);
  if (field === 'assignee_profile_id' && typeof expected === 'string') {
    if (expected.startsWith('user:')) {
      field = 'assignee_user_id';
      expected = expected.slice(5);
    } else if (expected.startsWith('agent:')) {
      expected = expected.slice(6);
    }
  }
  if (rule.operator === 'is_any_of') return Array.isArray(expected) && expected.includes(viewValue(task, field));
  const actual = comparable(field === 'assignee_user_id' ? humanId(task) : viewValue(task, field));
  expected = comparable(expected);
  if (rule.operator === 'contains') return actual.toLowerCase().includes(expected.toLowerCase());
  return rule.operator === 'not_equals' ? actual !== expected : actual === expected;
}

/** `arranged` ones keep the order they come in where no rule decides. */
export function sortViewTasks(tasks, order, humanId, arranged = false) {
  if (!order.length) return tasks;
  const fieldValue = (task, field) => {
    if (field === 'assignee_user_id') return humanId(task);
    const value = viewValue(task, field);
    return field === 'priority' ? priorities.indexOf(value) : value;
  };
  return tasks.sort((a, b) => {
    for (const {field, direction} of order) {
      const av = fieldValue(a, field);
      const bv = fieldValue(b, field);
      const compare = typeof av === 'number' && typeof bv === 'number' ? av - bv
        : typeof av === 'number' ? -1 : typeof bv === 'number' ? 1
        : comparable(av).localeCompare(comparable(bv), 'pt-BR', {sensitivity: 'accent'});
      if (compare) return direction === 'desc' ? -compare : compare;
    }
    return arranged ? 0 : String(a.id).localeCompare(String(b.id));
  });
}
