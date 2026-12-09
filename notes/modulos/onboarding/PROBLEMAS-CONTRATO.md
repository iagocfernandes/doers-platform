# Pendências do contrato · correção da rodada 02

As ferramentas `doers_onboarding_preferences`, `doers_onboarding_select`,
`doers_onboarding_discover`, `doers_onboarding_status` e
`doers_onboarding_verify` agora percorrem a ponte do Office e usam a identidade
da execução ativa. A leitura aceita membros; escolha, catálogo, estado e
verificação exigem owner, como a interface. Mutação exige chave e revisão;
verificação exige seleção autorizada do catálogo e confirmação da escrita.
Erros que indicam escrita incerta ou já realizada preservam a orientação de
recuperação na resposta estruturada. Nenhuma identidade vem dos argumentos
do modelo.

A migration `20261209210000_organization_tool_agent_actions.sql` acrescenta
RPCs para o papel `doers_tool_runtime`: conferem claims da organização/vínculo
e membership owner ativo na transação. O setter mantém recibo com ator,
vínculo e perfil; a verificação usa os recibos existentes, também com perfil.
A auditoria do executor registra toda chamada com identidade completa e sem
conteúdo da configuração. Publicação exige aplicar a migration e atualizar
a ponte Office de forma coerente; nada foi publicado nesta correção.

## Adaptadores nativos

O runtime registra `NativeChatProvider` quando a integração inclui o adaptador
da trilha Slack (`76e882112d86ebf9b9d7d2e91ba2f6a7220b1ebf`). Usa
`CommunicationClient` e revalida papel, provedor e perfil na mesma execução
antes de devolver a leitura. O teste de integração usou o código da trilha
irmã em uma fixture descartável com socket Unix e SQLite. O adaptador entrega
listagem de canais e leitura de mensagens. Busca, postagem e reações permanecem
fechadas no código da trilha Slack, que exige uma interface versionada para
as mutações.

`git ls-tree -r codex/modulos-notion backend/tool_providers` retorna vazio
em `b14901560db397d9d73b2574878864a5d6113d8d`. O registro explícito
de adaptadores no runtime tem regressão com fake para tarefas. O adaptador
nativo real de tarefas ainda depende da trilha Notion.

## Atualização condicional externa

`ExternalTasks.update_task` continua recusando atualizações de Notion/ClickUp:
os adaptadores atuais não implementam uma escrita condicional atômica da
revisão consultada. Ler uma revisão e escrever em duas chamadas não garante
CAS. A recusa impede sobrescrever uma edição concorrente. O teste existente
de `backend/test_tool_verification.py` comprova que essa chamada não chega ao
transporte; CAS só está comprovado com adaptador compatível na suíte do
executor. Não houve teste com contas externas ou garantia de capacidades
novas desses provedores. As referências de atualização descrevem o corpo e os
parâmetros aceitos sem uma precondição aplicável à revisão usada pelo contrato.
[Notion](https://developers.notion.com/reference/patch-page) · [ClickUp](https://developer.clickup.com/reference/updatetask)

## Comprovado localmente

- Os testes direcionados de onboarding, executor, runtime e ponte Office
  passaram, incluindo papel revogado na chamada seguinte, identidade da
  execução, escopo da resposta, seleção, catálogo e verificação.
- PGlite descartável aplicou a migration e passou o teste SQL de claims,
  owner/operator, revogação, revisão, replay, colisão e perfil.
- Quatro testes da trilha Slack e a integração do runtime com o socket
  descartável passaram. A fixture lista canais e lê mensagens com o perfil
  nomeado e recusa o perfil raiz sem vínculo com o canal.

O item 7 da revisão fica **parcialmente corrigido**. A integração ainda depende
do adaptador de tarefas, de busca e mutações de Comunicação e de uma
precondição de revisão aplicável às atualizações externas.
