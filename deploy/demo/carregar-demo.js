// Carrega deploy/demo/operacao-tde.json num agente pela API do painel, com a sessão de quem está logado.
// Uso no console do painel (aba do painel, logado como owner/operator):
//   await carregarDemo(dados, {organizationId: 'UUID', agentId: 'UUID'})
// As chaves de idempotência são fixas: rodar de novo devolve os mesmos itens, sem duplicar.
// Não executa nem agenda tarefas: o agente só age se alguém clicar em Executar.
async function carregarDemo(dados, {organizationId, agentId}) {
  const auth = JSON.parse(sessionStorage.getItem('doers-platform-auth'));
  const token = auth.access_token || auth.currentSession?.access_token;
  const base = `/api/agents/${agentId}/work`, q = `?organization_id=${organizationId}`;
  const post = async (path, body) => {
    const r = await fetch(base + path + q, {method: 'POST', body: JSON.stringify(body),
      headers: {Authorization: 'Bearer ' + token, 'X-Doers-Client': 'panel', 'Content-Type': 'application/json'}});
    const json = await r.json().catch(() => null);
    if (!r.ok) throw new Error(`${path}: ${r.status} ${JSON.stringify(json?.detail || json)}`);
    return json.item || json;
  };
  const project = await post('/projects', {...dados.project.body, idempotency_key: dados.project.key});
  const tasks = [];
  for (const t of dados.tasks) tasks.push(await post('', {...t.body, project_id: project.id, idempotency_key: t.key}));
  const page = await post('/workspace-pages', {...dados.page.body, idempotency_key: dados.page.key});
  return {project: [project.id, project.name], tasks: tasks.map(t => [t.id, t.title, t.status]), page: [page.id, page.title]};
}
