# Frente D — Notion, fatia de tarefas

Base de integração: `7a9caf5`. A busca existente `notion_search_pages` localiza bases e fontes de dados visíveis à conta. `notion_read_source` consulta o esquema de uma fonte autorizada para identificar o título, a propriedade de status e as opções disponíveis. A criação e a edição trabalham com uma fonte (`data_source_id`) e uma base (`database_id`) explícitas; a edição altera o status da mesma página criada. O Office mostra os dados para confirmação única e o broker confere novamente conta, destino, esquema e autorização. A escrita só retorna sucesso após releitura. Um envio cujo resultado não possa ser verificado fica incerto, sem repetição automática da mesma aprovação.

A configuração privada do serviço guiado `composio.notion_sources` passa a ser somente compatibilidade inicial. Enquanto não houver decisão pelo painel, uma única fonte legada é projetada como `origin: binding`. Múltiplas fontes legadas aparecem como `origin: binding`, `state: unselected`, sem destino nem operações; o owner pode escolher uma ou revogar explicitamente essa política antiga. A primeira seleção ou revogação cria estado privado por organização, agente, perfil, ator e conta. Esse estado tem precedência permanente sobre o binding; uma revogação grava tombstone e não é desfeita ao reiniciar, reconectar ou voltar a encontrar o UUID legado.

## Contrato para painel e onboarding

Todos os endpoints exigem identidade autenticada, organização/agente/perfil reais e mesma origem. Respostas usam `Cache-Control: no-store` e expõem somente `account.ref` opaco, nunca ID Composio, token ou credencial.

- `GET /api/agents/{agent_id}/integrations/notion/destination`: retorna `account`, `destination`, `revision`, `origin`, `state`, `operations`, `available` e `read_only`. Owner vê o schema selecionado; operator/viewer recebem `destination: null` e `operations: []`.
- `GET .../notion/destination/sources?query=`: somente owner. Busca no máximo 20 candidatos no Notion e relê até oito fontes; devolve apenas schemas compatíveis (`title` único e ao menos um `status`). Falha da conta/provedor não é escondida como fonte incompatível.
- `POST .../notion/destination`: somente owner, corpo `{source_id, expected_revision, idempotency_key}`. A fonte é relida via Composio, a identidade owner é conferida novamente e só então o estado é gravado por CAS.
- `POST .../notion/destination/revoke`: somente owner, corpo `{expected_revision, idempotency_key}`. Funciona mesmo com conta desconectada ou trocada e bloqueia imediatamente novas preparações/execuções.

`state` é um de `unselected`, `selected`, `revoked`, `account_changed` ou `account_unavailable`. `origin` é `none`, `binding`, `owner` ou `revoked`. Uma conta trocada mantém o destino anterior visível somente ao owner para revisão, mas expõe zero operações até nova seleção. `operations` usa o mesmo resumo de capacidades de Hermes; hoje inclui `notion_create_item` e `notion_update_item_status` quando destino, conta e aprovação Office estão válidos.

O broker persiste conta, ref opaco, ator, fonte e revisão. A capability de Steve/Hermes inclui `destination` e `destination_revision` somente quando a conta+ator atuais ainda correspondem à política efetiva. A revisão entra na confirmação e é conferida outra vez dentro de `BEGIN IMMEDIATE`, antes da reserva idempotente e em uma transação que impede revogação concorrente de ultrapassar a execução. O socket privado aceita essas operações apenas como fronteira confiável do serviço do painel; `OfficeConnectedTools` não as encaminha.

O suporte está limitado a propriedades Notion dos tipos `title` e `status` e a opções de status existentes; outros tipos e operações sobre views, documentos ou fontes não estão incluídos. Antes da publicação, o chat principal deve instalar os serviços e o overlay Hermes compatíveis, configurar o banco Office de aprovação e ensaiar na Doers. A escolha e a revogação da fonte Notion são feitas no painel pelo proprietário, sem editar o binding. Uma nova solicitação após resultado incerto exige verificar a fonte para evitar duplicação.

## Evidência local

`/private/tmp/doers-frente-a-venv/bin/python -m unittest backend.test_notion_office backend.test_notion_office_flow backend.test_clickup_office backend.test_clickup_write backend.test_clickup_task_service backend.test_integration_capabilities backend.test_connected_read_catalog backend.test_integration_read_broker backend.test_guided_integration_service backend.test_office_work_proposals backend.test_integration_configuration_service backend.test_office_actions` — 133 testes passaram. Todos os provedores da fixture são simulados; não houve escrita externa.

O adaptador fixa a versão `2025-09-03`. A distinção entre base, fonte de dados e página segue o [modelo de parent do Notion](https://developers.notion.com/reference/parent-object); a fonte é consultada pelo [endpoint de leitura de data source](https://developers.notion.com/reference/retrieve-a-data-source).

## Validação da seleção no painel

A suíte Python completa executou 1.065 testes, com quatro ignorados. `node --test tests/notion-destination.dom.test.mjs` passou 4/4 e `npm run check:tenant` passou. As fixtures simulam conta, Notion e Hermes; não houve escrita externa.
