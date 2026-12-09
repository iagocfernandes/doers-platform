# Contrato entre os módulos (não altere sozinho)

Este contrato é compartilhado pelos branches `codex/modulos-notion`,
`codex/modulos-slack` e `codex/modulos-onboarding`. Se ele não servir, descreva o
problema em `notes/modulos/<trilha>/PROBLEMAS-CONTRATO.md` e siga com a melhor
aproximação; a rodada de integração resolve.

## Preferência da organização

Tabela aditiva (migration Supabase + teste RLS) `organization_tool_preferences`:

| coluna | tipo | observação |
| --- | --- | --- |
| organization_id | uuid | FK organizations, parte da PK |
| kind | text | `tasks` ou `communication`, parte da PK |
| provider | text | `tasks`: `doers`, `notion`, `clickup` (P2: `asana`, `trello`, `monday`, `linear`). `communication`: `doers`, `slack`, `microsoft_teams` (P2: `googlechat`) |
| config | jsonb | destino escolhido (ex.: id do banco Notion, lista ClickUp, canal padrão Slack). Nunca segredos |
| connection_ref | text | referência à conexão Composio já existente; nunca token |
| verified_at | timestamptz | só preenchido após verificação real de leitura **e** escrita |
| updated_by | uuid | usuário |
| updated_at | timestamptz | |

Ausência de linha = `doers` (nativo). Somente owner altera; operator/viewer leem.
API: `GET /api/organization/tool-preferences`, `PUT /api/organization/tool-preferences/{kind}`
(com `expected_updated_at`), `POST /api/organization/tool-preferences/{kind}/verify`.

## Interface de provedores (Python)

`backend/tool_providers/base.py` (dono: trilha onboarding) define:

```python
class TaskProvider(Protocol):
    provider_id: str
    def list_projects(self, ctx, *, cursor=None, limit=50) -> Page: ...
    def list_tasks(self, ctx, *, project_id=None, query=None, filters=None, cursor=None, limit=50) -> Page: ...
    def get_task(self, ctx, task_id) -> Task: ...
    def create_task(self, ctx, draft: TaskDraft, *, idempotency_key) -> Task: ...
    def update_task(self, ctx, task_id, patch: dict, *, expected_revision, idempotency_key) -> Task: ...
    def comment_task(self, ctx, task_id, text, *, mentions=(), idempotency_key) -> Comment: ...

class ChatProvider(Protocol):
    provider_id: str
    def list_channels(self, ctx, *, cursor=None, limit=100) -> Page: ...
    def read_messages(self, ctx, channel_id, *, thread_id=None, cursor=None, limit=50) -> Page: ...
    def post_message(self, ctx, channel_id, text, *, thread_id=None, mentions=(), idempotency_key) -> Message: ...
    def react(self, ctx, channel_id, message_id, emoji, *, idempotency_key) -> None: ...
    def search_messages(self, ctx, query, *, cursor=None, limit=20) -> Page: ...
```

`ctx` carrega organização, ator (usuário ou agente: UUID pai + perfil) e papel.
Erros: `ProviderNotConnected`, `ProviderPermissionDenied`, `ProviderConflict`,
`ProviderUnavailable`. Tipos `Task`, `TaskDraft`, `Comment`, `Message`, `Page`
são dataclasses em `base.py` com `id`, `url` (quando houver) e `raw_ref` opaco.

- `backend/tool_providers/native_tasks.py` — dono: trilha **notion** (adapta o Espaço de trabalho).
- `backend/tool_providers/native_chat.py` — dono: trilha **slack** (adapta a Comunicação).
- `backend/tool_providers/notion.py`, `clickup.py`, `slack.py`, `teams.py`,
  `registry.py` (resolve o provedor da organização) — dono: trilha **onboarding**.
- Trilhas notion/slack: se `base.py` ainda não existir no seu branch, crie uma cópia
  fiel do trecho acima em `backend/tool_providers/base.py`; a integração unifica.

## Ferramentas dos agentes

Os agentes recebem ferramentas `doers_tasks_*` e `doers_chat_*` (mesmos nomes
das operações acima) que sempre passam pelo `registry`. Com provedor `doers`,
caem nos módulos nativos; com provedor externo, na integração autorizada. Sem
conexão verificada, a ferramenta devolve `ProviderNotConnected` com orientação,
nunca cria silenciosamente no nativo.
