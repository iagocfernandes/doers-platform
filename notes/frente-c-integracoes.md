# Frente C · Contas conectadas e ações disponíveis

## Consulta compartilhada

```http
GET /api/agents/{agent_id}/integrations/{integration_id}/capabilities?organization_id={organization_id}&profile_id={profile_id}&context=office_chat
X-Doers-Client: panel
Authorization: Bearer <sessão autenticada>
```

A resposta usa `Cache-Control: no-store`. A API autentica o ator e resolve organização, agente e papel. O serviço privado confere o perfil no inventário do vínculo e a conta no Composio. A chamada entre serviços usa `integration_action_capabilities` com a mesma identidade, `actor_id`, `integration_id` e `context`, resolvidos pelo chamador a partir de contexto autorizado.

| Campo | Significado |
|---|---|
| `organization_id`, `agent_id`, `profile_id` | Identidade efetiva. `agent_id` é o UUID pai. |
| `integration_id`, `context` | Identificador do catálogo e superfície solicitada. |
| `account.state`, `account.ref` | Estado observado da conta. A referência opaca pertence à conta ativa do ator naquele perfil e muda quando a conta é substituída. Nos demais casos é `null`. |
| `actions[]` | Ações admitidas naquele contexto. Use `id` para lógica e `label` para exibição. `impact` admite `read` e `high_impact` nesta fatia. `requires_confirmation` informa a necessidade de confirmação. |
| `reason_code` | Motivo quando `actions` está vazia. A consulta pode indicar conexão ou autorização pendente, consentimento de outro ator, integração indisponível, contexto sem executor ou ausência de ação implementada. |

`GET /integrations` inclui a mesma projeção por conta observada em `integrations[].capability`, no contexto `office_chat`. No Hermes, `doers_integration_capabilities` usa o perfil e o ator da conversa e continua disponível após a revogação. As ferramentas de execução são selecionadas pela mesma regra de capacidades. Contas e ações sem confirmação no serviço aparecem sem disponibilidade. Permissões específicas de objetos do provedor continuam sujeitas à verificação na execução.

| Contexto | Cobertura na primeira fatia |
|---|---|
| `office_chat` | Leituras já registradas e envio Gmail com confirmação humana e escopos concedidos. |
| `panel_assistant` | Leituras da conta consentida pelo ator para o principal atual, confirmado no servidor. |
| `task_manager`, `slack` | Consulta da conta e ações vazias até D e E registrarem os respectivos executores. Uma conta conectada sem executor naquele contexto retorna `integration_context_unsupported`. |

Nas consultas e execuções da lateral, o broker confere o principal no registro privado de perfis do Hermes por organização e agente. O Office vincula o ator e o perfil à conversa autenticada. Após trocar o principal, consultas com o perfil antigo retornam 404 e a conversa antiga fica disponível para leitura do histórico. O envio de uma nova mensagem nessa conversa retorna 409. Quando a identidade atual não pode ser confirmada, o serviço retorna 503. O caminho legado do Google Agenda segue disponível nas conversas comuns compatíveis.

Os chamadores das frentes D e E devem consultar no contexto real do uso. Para catálogo e descoberta, permanece o endpoint existente `GET /api/agents/{agent_id}/integrations/catalog` com `query`, `category` e `cursor`. Configurações API/MCP manuais continuam no runtime opt-in. A presente consulta cobre contas hospedadas pelo Composio.

## Descoberta na conversa aberta

Referências desta revisão são a aplicação publicada registrada como `284ca5e` e a candidata local `446abb2`. Ambas passam a sessão ao seletor do Hermes em cada turno do chat Doers. A candidata usa esse mesmo caminho para reobservar as contas consentidas pelo ator e orientar a execução de leituras e escritas disponíveis.

O Hermes chama `doers_integration_capabilities({})` para descobrir ações quando a pessoa pede dados ou uma ação externa, mesmo sem citar o serviço. A chamada com `integration_id` continua disponível para conferir uma conta específica. A resposta geral inclui `context`, `coverage` e `actions[]`. Cada ação traz `integration_id`, `id`, `label`, `impact` e `requires_confirmation`.

| Cobertura | Interpretação |
|---|---|
| `confirmed` | O serviço verificou as contas elegíveis. Uma lista vazia indica ausência de ações admitidas naquele momento. |
| `partial` | Algumas observações falharam ou ficaram fora do orçamento de tempo. Só as ações verificadas aparecem. |
| `unavailable` | A observação não pôde confirmar nenhuma conta elegível. O agente deve informar a incerteza e orientar a conferência em Integrações. |

O contrato privado compartilhado é a leitura `integration_action_tools` com o contexto, a organização, o agente, o perfil e o ator resolvidos pelo adaptador. O Office usa a conversa autenticada e seleciona novamente as ferramentas a cada turno, mantendo o ID da sessão. Leituras e escritas revalidam as permissões na execução. A descoberta é apenas leitura, inclusive quando o catálogo inclui escritas sujeitas à confirmação.

Para o WhatsApp, a frente do canal pode reutilizar a projeção após resolver o ator e o perfil a partir da conversa autorizada e registrar o contexto próprio. A confirmação para uma escrita deve estar vinculada à ação, aos argumentos, à conta e ao mesmo ator da conversa. O aceite local desta revisão cobre o chat Doers com Auth, Hermes, Composio e Gmail simulados.

## Prova de escrita com Gmail

O adaptador de envio veio da referência local `d871abc`. A autorização de envio precisa cobrir a leitura da identidade da caixa e o envio da mensagem. O Office mostra remetente, destinatários, cópias, assunto e conteúdo de texto antes de oferecer **Permitir uma vez** ou **Negar**. O broker confere a decisão pelo registro local do Office, vinculado à execução, ao ator, ao perfil, à conta e à prévia exibida. Depois relê o vínculo e o consentimento no Composio e confere o remetente no Gmail. Um identificador de aprovação repetido devolve o mesmo recibo. Se o provedor puder ter aceitado o envio e o recibo se perder, a mesma solicitação fica bloqueada para evitar duplicidade.

O serviço precisa receber `--office-approval-database` apontando para o banco Office daquela instalação, usado em modo somente leitura. O Office cria a tabela de aprovação de forma aditiva na inicialização. Painel, Office, broker de configuração, serviço Composio e overlay Hermes precisam estar na mesma revisão compatível. Os sockets privados e os arquivos dos respectivos serviços são parte da fronteira de confiança. O aceite no Steve precisa confirmar o SHA instalado e a ida e volta do cartão de aprovação no Hermes instalado.

## Matriz local

| Superfície | Perfil e conta | Resultado da fixture |
|---|---|---|
| Painel e ferramenta Hermes | `sales`, Gmail simulado | Mesmos IDs de ações, estado e referência. Outro perfil e outro ator sem herança. |
| Assistente do painel | `default` e `sales`, contas simuladas distintas | O painel e a execução consultam a caixa do principal atual. A troca bloqueia a lateral anterior e a revogação tira a leitura do novo principal. |
| Escritório | `sales`, caixa e destinatários `example.test` | Negar, parâmetros adulterados e chamada privada sem aprovação bloqueiam o envio. Aprovar gera um recibo e o replay devolve o mesmo recibo. |
| Painel e Escritório | `sales`, conexão original e nova conexão | Desconectar revoga e remove a ação. Revogação externa é detectada na execução. A confirmação antiga falha após reconexão. Uma nova confirmação permite retomar. |
| Escritório | `sales`, resposta do provedor perdida | Repetição da mesma aprovação bloqueada após um único envio simulado. |

Reproduza com `python -m unittest backend.test_integration_capabilities -v` e `npm run check:tenant`. A fixture usa Auth, Composio, Gmail e resposta do Hermes simulados. O overlay foi aplicado em duas passagens a arquivos upstream do Hermes `3b421578`. A rodada local usa a candidata Doers `0b45ac6`. A publicação e o aceite no Steve da Doers estão com o chat principal.

Referências do Google [identidade da caixa](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users/getProfile) e [envio](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/send). Referências do Hermes [fila de aprovação](https://github.com/NousResearch/hermes-agent/blob/3b421578/tools/approval_gateway_wait.py) e [controle nativo de runs](https://github.com/NousResearch/hermes-agent/blob/3b421578/gateway/platforms/api_server_runs.py).
