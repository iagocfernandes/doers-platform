# Administração dos agentes Hermes pelo app · 09/12/2026

Regra de produto: nenhuma outra feature é liberada antes que as seis áreas abaixo estejam
operacionais no app — memória, rotinas, processos (skills), criação/ajuste de agentes,
integrações e canais. “Operacional” significa: escrita pelo painel, confirmada por leitura
do Hermes, com teste nativo homologado e validação visual (desktop e celular).

## 1. Estado por área

| Área | Já existia | Entregue nesta branch | Falta para “operacional” |
| --- | --- | --- | --- |
| Memória | Consultar e editar item | **Incluir** (memória do agente ou perfil do usuário) e **remover** com confirmação | Homologar o writer nativo; busca/filtro |
| Rotinas | Pausar/ativar, renomear, reagendar | **Criar** (nome, instrução, frequência, processos) e **excluir** com confirmação | Editar instrução (decisão §6), destino por canal, executar agora |
| Processos (skills) | Somente leitura | **Ativar/desativar** por perfil (`skills.disabled`) | Criar/editar/remover `SKILL.md`, restrição por canal |
| Agentes (nome, SOUL) | Criar, editar nome/função/SOUL/aparência, ocultar, “Só Steve” | — | Arquivar/restaurar perfil sem apagar histórico |
| Integrações | Catálogo Composio, conexão hospedada, importação MCP por perfil | — | Verificação real de conexão MCP, reautorizar, remover com prova |
| Canais | WhatsApp (QR, sessão, política de acesso) | — | Telegram, Slack, Discord e e-mail; estado verificado por canal |

Comprovado nesta branch: testes unitários, HTTP, DOM e um fluxo de navegador contra o
`ControlBroker` real com adaptadores nativos de fixture. **Não comprovado:** a chamada às
funções nativas do Hermes de produção (ver §6). Nada foi publicado.

## 2. Arquitetura

```
Navegador (live.js + agent-admin-ui.js)
   │  HTTPS same-origin, X-Doers-Client: panel, JSON, Bearer Supabase
   ▼
Painel FastAPI (app.py + agent_admin_routes.py)
   │  agent_context(): membership → organização → vínculo; mutate=True exige owner/operator
   │  validação de borda; profile_id repassado sem fallback
   ▼  AF_UNIX /run/doers-control/broker.sock (um verbo por requisição)
ControlBroker (broker.py + agent_admin.py)
   │  profile_reader(): só perfis registrados, sem symlink
   │  profile_scope(): HERMES_HOME do perfil + escopo de segredos
   │  auditoria SQLite (chave de idempotência, digest, antes/depois SEM conteúdo;
   │    versões e sugestões de regra oficial COM conteúdo, em tabelas próprias)
   ▼
Hermes nativo (cron.jobs, hermes_cli.config, memory writer)
```

Invariantes aplicadas a toda escrita nova:

1. **Identidade** (organização, UUID pai, perfil). A URL leva `organization_id` e `profile_id`;
   o broker resolve a home só a partir do registro do servidor.
2. **Revisão**: rotina = sha256 dos campos de controle; processo = sha256 da seção `skills`
   do `config.yaml`; memória = `memory:{seção}:{índice}:{fingerprint}`. Revisão velha → 409.
3. **Idempotência**: `idempotency_key` UUID por tentativa. Mesmo corpo → replay; corpo
   diferente → `idempotency_conflict`; recusa definitiva fica `rejected`, falha desconhecida
   fica `pending` e bloqueia nova tentativa com a mesma chave.
4. **Readback**: a resposta só é sucesso depois de reler o Hermes e confirmar o efeito.
5. **Capacidade anunciada, não presumida**: o broker sonda o Hermes instalado
   (`native_memory_capabilities`, assinatura de `create_job`). Sem suporte, o botão não aparece
   e a escrita responde `*_unsupported` (501).
6. **Viewer** recebe todas as capacidades rebaixadas (inclusive `processes` e `removable`).
7. **Sem conteúdo privado em auditoria ou leitura**: memória e instrução de rotina entram só
   como sha256; a instrução nunca volta na resposta. Exceção: a regra oficial guarda a Skill inteira para
   poder restaurá-la. Se a Skill tiver uma senha, ela fica também nesse banco; a tela a oculta. Trate o
   banco e suas cópias como dado privado.
8. **Modo local** continua somente leitura (405).

Compatibilidade de publicação: painel novo + broker antigo esconde os botões (capacidades
ausentes) e um verbo desconhecido responde `invalid_change`. Ainda assim, publique painel e
broker juntos, seguindo o procedimento do `ARQUITETURA.md`.

## 3. Contratos de API

Todas: `POST`, JSON ≤ 16 KiB, `?organization_id=…&profile_id=…`, owner/operator.

| Rota | Corpo | Verbo do broker |
| --- | --- | --- |
| `/api/agents/{id}/memory` | `{section: "memory"\|"profile", text, idempotency_key}` | `memory_add` |
| `/api/agents/{id}/memory/{node_id}/remove` | `{revision: node_id, idempotency_key}` | `memory_remove` |
| `/api/agents/{id}/routines` | `{name, prompt, schedule: {expression, timezone}, skills: [], idempotency_key}` | `routine_create` |
| `/api/agents/{id}/routines/{job_id}/remove` | `{revision, idempotency_key}` | `routine_remove` |
| `/api/agents/{id}/processes/{process_id}/activation` | `{enabled, revision, idempotency_key}` | `process_activation` |

Leituras alteradas: `GET …/memory` → `capabilities.add/delete`, `entries[].removable`;
`GET …/routines` → `capabilities.create`, `routines[].capabilities.remove`;
`GET …/processes` → `revision`, `processes[].revision/protected/capabilities.toggle`.

Limites: memória ≤ 12.000 caracteres, sem separador `§`, sem padrão de segredo; rotina com
nome ≤ 160, instrução ≤ 8.000 sem segredo, cron de 5 campos e fuso IANA válido, até 10
processos ativos do mesmo perfil, até 100 rotinas; destino fixo `local` (sem envio externo).
Processos protegidos: `hermes-agent` e `i-have-adhd`.

## 4. Exemplos de implementação

**Memória** — `backend/memory_view.py`
```python
def add(self, section, text):
    if not (self.native_capabilities or {}).get('add'):
        raise MemoryError('memory_unsupported', 501)
    text = _valid_text(text)                      # tamanho, separador, segredo
    self._native('add', section, text=text)       # writer nativo com lock do Hermes
    result = self.snapshot(editable=True)
    if not any(e['section'] == section and e['text'] == text for e in result['entries']):
        raise MemoryError('memory_rejected', 400) # readback obrigatório
    return result
```

**Rotinas** — `backend/agent_admin.py`
```python
params = inspect.signature(jobs.create_job).parameters
if not {'prompt', 'schedule', 'name', 'deliver'} <= set(params):
    raise BrokerError('routine_unsupported', 501)    # nunca adivinhar assinatura
job = jobs.create_job(prompt=..., schedule=expr, name=..., deliver='local', skills=[...])
jobs.update_job(job['id'], {'schedule': jobs.parse_schedule(expr), 'timezone': tz})
```

**Processos** — `backend/agent_admin.py` + `broker.activate_process`
```python
config = NativeSkillConfig().read()                       # dentro do profile_scope
if skills_revision(config.get('skills') or {}) != change['revision']:
    raise BrokerError('stale_revision', 409)
NativeSkillConfig().write(toggled_skills(config, name, identifier, enabled))  # só skills.disabled
```

**UI** — `dist/agent-admin-ui.js` (formulários e confirmação) ligado em `dist/live.js`:
```js
if(await confirmAction({title:'Excluir rotina?',message:'…',confirmLabel:'Excluir rotina'}))
  removeRoutine(routine);   // POST …/routines/{id}/remove {revision, idempotency_key}
```

**Agentes — arquivar perfil (proposta, fase 4)**
```python
# AgentProfiles.archive(profile_id, body, actor): revisão + idempotência; marca archived=True,
# remove da composição visível, pausa rotinas do perfil via NativeCron, preserva home e histórico.
```

**Canais — Telegram (proposta, fase 5)**
```python
# Broker de integrações recebe {bot_token} só por POST same-origin, grava com
# save_env_value_secure('TELEGRAM_BOT_TOKEN', …) no escopo do perfil, habilita
# platforms.telegram no config e só mostra "Conectado" após gateway_state.json confirmar.
```

## 5. Plano por fases

| Fase | Escopo | Estimativa | Saída |
| --- | --- | --- | --- |
| 0 ✅ | Memória incluir/remover, rotinas criar/excluir, processos ativar/desativar | feito | Esta branch |
| 1 | Homologação nativa no runtime do Steve: smoke com Hermes real em fixture `/tmp` para memory writer, `create_job/remove_job`, `atomic_config_replace` de `skills` | 2–3 dias | Módulo pronto (`backend/native_admin_smoke.py`); falta rodar no servidor (janela do marco 7) |
| 2 | Rotinas completas: editar instrução (após decisão §6), destino por canal conectado, executar agora com aprovação | 4–5 dias | CRUD completo de rotinas |
| 3 | Processos: criar/editar/remover `SKILL.md` via gerenciador nativo, histórico de versão, restrição por canal | 5–7 dias | Autoria de skills |
| 4 | Agentes: arquivar/restaurar perfil, conferência de SOUL aplicado em nova sessão | 2–3 dias | Ciclo de vida do agente |
| 5 | Canais: Telegram, Slack, Discord, e-mail — credencial privada, política de acesso, estado verificado | 8–12 dias | Canais além do WhatsApp |
| 6 | Integrações: verificação real de MCP, reautorizar, remover com prova | 3–4 dias | Estado “verificada” |
| 7 | Teste integrado, validação visual com conta autorizada, documentação e gate de liberação | 2–3 dias | Liberação das 6 áreas |

Total estimado: 26–37 dias úteis de um desenvolvedor. Fases 2–6 podem paralelizar após a 1.

### Fase 1 · roteiro no servidor

O módulo `backend/native_admin_smoke.py` passa pelos mesmos verbos do
broker que o painel usa:

- memória: incluir, repetir com a mesma chave, recusar duplicata, remover e
  preservar a vizinha;
- rotina: criar com entrega `local`, conferir a releitura, recusar revisão
  velha e processo desconhecido, excluir;
- processo: desativar e reativar, recusar revisão velha e processo protegido;
- aprendizados: o agente cria, altera e apaga um processo; uma pessoa desfaz,
  refaz, recupera, arquiva e traz de volta; recusar processo travado e registro velho;
- regra oficial: aprovar, publicar, restaurar e encerrar; levar a mesma regra a um segundo
  perfil, atualizar os dois, recusar a mudança pelo agente e tirar a regra do segundo;
- auditoria: confirmar que não guarda texto de memória nem de rotina.

Ele só aceita home em `/tmp/doers-admin-native-*`, bloqueia rede, subprocessos
e escrita fora da fixture, e não inicia scheduler, gateway nem inferência.

No servidor, `deploy/run-native-admin-smoke.sh` o roda como `steve-staging`
com a mesma entrada do broker de controle (`pm/_venv_entry.py`, interpretador e
site-packages do runtime do Steve). Ele usa o código publicado em
`/srv/doers/platform/app` e apaga o home de `/tmp` ao terminar. O passo a passo
está em [janelas/marco-7-admin-nativa.md](janelas/marco-7-admin-nativa.md).

| Saída | Significado | Próximo passo |
| --- | --- | --- |
| `NATIVE_ADMIN_SMOKE_OK hermes=<versão>` (código 0) | As funções nativas usadas pelo painel funcionam nessa versão | Registrar a versão como homologada em `docs/decisoes/decisoes-plataforma.md`; liberar as fases 2–6 |
| `NATIVE_ADMIN_UNSUPPORTED hermes=<versão>: …` (código 2) | Falta a função listada; o painel esconde a ação correspondente | Decidir entre adaptar o adaptador nativo ou atualizar o Hermes |
| Traceback (código 1) | A função existe, mas o contrato divergiu | Corrigir o adaptador em `backend/agent_admin.py` ou `backend/memory_view.py` e rodar de novo |

`backend/test_native_admin_smoke.py` roda o mesmo script com os dublês dos
testes. Isso garante que o script continue executável, mas **não** substitui a
execução com o Hermes real.

## 6. Riscos e decisões pendentes

- **Funções nativas não verificadas.** O Hermes não está neste ambiente nem no CI. O
  adaptador de memória procura `agent.learning_mutations.add_node/remove_node` e, na falta,
  `MemoryStore.add/remove` (`tools.memory_tool_store` ou `tools.memory_tool`). Rotinas exigem
  `cron.jobs.create_job(prompt, schedule, name, deliver[, skills])` e `remove_job`. Se o
  Hermes homologado divergir, a UI esconde a ação (memória) ou responde `routine_unsupported`.
  A fase 1 decide.
- **Instrução das rotinas é privada por desenho** (testes garantem que não vaza). Editar
  exige decidir se owner/operator podem ler a instrução. Até lá: criar com instrução só de
  escrita; para mudar, exclua e recrie.
- **`skills.disabled` sem lock nativo conhecido.** Há checagem otimista dupla (arquivo e leitor
  nativo); uma escrita concorrente de outro processo entre leitura e escrita ainda é possível.
- **Novas sessões.** Memória, processos e SOUL valem para novas sessões; conversas abertas
  mantêm o estado anterior. A interface informa isso em cada área.

## 7. Checklist de testes

Automatizados (rodam no CI):
- [x] `backend/test_agent_admin.py`: view, broker, adaptadores nativos e HTTP (30 testes).
- [x] `tests/agent-admin-ui.dom.test.mjs`: formulários, cron, confirmação, escape (6 testes).
- [x] Suíte Python completa, `npm run check`, `check:office3d`, `check-agent-context.mjs` e
      demais passos Node do CI.

Navegador (fixture com `ControlBroker` real; repetir antes de cada fase):
- [x] Incluir memória nas duas seções; segredo recusado no cliente; cancelar/confirmar remoção.
- [x] Criar rotina com processo e horário; instrução não reexibida; excluir.
- [x] Desativar e reativar processo; processo protegido sem botão.
- [x] `profile_id` presente em todas as escritas; desktop 1366px e celular 390px sem erros.

Pendentes (exigem ambiente autorizado):
- [ ] Smoke nativo da fase 1 com o Hermes homologado.
- [ ] Conta viewer real: nenhuma ação de escrita visível.
- [ ] Perfil nomeado: memória/rotina/processo criados só nele (conferir home no servidor).
- [ ] Rotina criada dispara no horário e grava resultado local, sem envio por canal.
- [ ] Processo desativado não aparece numa nova sessão; aparece após reativar.
- [ ] Teclado móvel: rascunho de memória/rotina preservado após erro e troca de foco.
- [ ] Publicação coerente painel + broker; auditoria sem texto de memória/instrução.
