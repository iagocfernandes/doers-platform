# Destino de tarefas ClickUp

Base da entrega: `9bc3668`. O proprietário usa Integrações no perfil efetivo do agente para consultar, selecionar ou revogar uma lista ClickUp. A conta conectada e o ator consentidor são conferidos; a escolha é persistida por organização, agente, perfil, ator, conta e revisão. O mesmo destino e as operações efetivas são projetados pela capability para o Hermes. Cada criação ou edição continua sujeita à confirmação e à verificação pelo ClickUp.

O broker revisa o destino antes de gravar e antes da escrita de tarefas. Chaves idempotentes impedem repetir a mesma solicitação; a revisão detecta mudanças concorrentes. A revogação grava tombstone, inclusive com conta desconectada, e prevalece sobre `composio.clickup_lists` legado. Um único destino legado é mantido até escolha/revogação; múltiplos destinos legados exigem decisão do proprietário e ficam bloqueados. A conta substituída não herda a seleção anterior.

A descoberta percorre listas de espaços e de pastas visíveis à conta, com orçamento de oito chamadas e resultado parcial sinalizado. A busca filtra apenas a porção percorrida: em espaços grandes, algumas listas não aparecerão até existir paginação/navegação dirigida. A seleção confere novamente o ID exato na conta. Visualizar uma lista não garante escrita no provedor; o ClickUp aplica suas permissões ao executar. Esta fatia cobre criação e alteração de título de tarefas, não outros campos.

## Contrato para onboarding

Todos os endpoints exigem organização, agente, perfil e sessão autenticados; somente proprietário descobre, seleciona ou revoga. `GET /api/agents/{agent_id}/integrations/clickup/destination` retorna estado, conta opaca, revisão, origem, destino e operações; usuários sem papel de proprietário recebem detalhes redigidos. `GET .../destination/lists?query=` retorna listas descobertas e `truncated`. `POST .../destination` recebe `list_id`, `expected_revision` e `idempotency_key`; `POST .../destination/revoke` recebe revisão e chave. Os estados são `unselected`, `selected`, `revoked`, `account_changed` e `account_unavailable`.

O app em fixture de `scripts/serve-clickup-destination-fixture.py` usa somente loopback, dados fictícios e memória; não chama ClickUp, Supabase ou Hermes reais. A publicação e o ensaio com conta real dependem da coordenação principal. As rotas de descoberta seguem os endpoints oficiais [listas sem pasta](https://developer.clickup.com/reference/getfolderlesslists) e [listas em pasta](https://developer.clickup.com/reference/getlists).

## Evidência local

A suíte Python executou 1.165 testes, com 11 ignorados. Os testes DOM dos destinos ClickUp e Notion passaram 10/10, e `npm run check:tenant` passou. No navegador, o aplicativo completo da fixture abriu o perfil Steve, mostrou a lista fictícia Operações, confirmou seleção e operações e exibiu o estado revogado após a revogação. Isso verifica o fluxo com broker simulado; não prova acesso a uma conta real.
