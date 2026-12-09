# Progresso · onboarding

## Rodada 01 · 9 de dezembro de 2026

### Implementado

- **O-001–O-012 e O-017.** Duas perguntas, uma por tela, com Doers recomendado
  e opções Notion, ClickUp, Slack e Microsoft Teams. O titular chega pelo
  pós-convite ou pelo menu da organização. As escolhas podem ser adiadas ou
  alteradas. Membros sem permissão de escrita veem o resumo.
- **O-013–O-016.** Preferência por organização e tipo. A leitura usa o JWT do
  membro com RLS. Um RPC de titular confere a revisão `expected_updated_at` e
  preserva o resultado por chave de idempotência. O recibo registra ator,
  escolha anterior e nova escolha. A seleção aceita somente provedor, revisão
  e chave. [RLS no Supabase](https://supabase.com/docs/guides/database/postgres/row-level-security)
- **O-018–O-020.** Leitura estruturada da preferência por organização, vínculo
  e perfil Hermes explícito. A ponte Office grava o gestor no contexto de
  cada turno. Se o gestor externo está pendente ou se a consulta falhar, a
  ponte orienta a configuração e bloqueia propostas e efeitos automáticos
  de tarefas nativas. Conversas e tarefas existentes continuam disponíveis
  para uso manual. O registry já sinaliza conexão pendente. Falta registrar
  as operações no Hermes.

### Comprovado

| Verificação | Resultado |
| --- | --- |
| Node 24.23.0 e jsdom 31.0.1 do lockfile | Builds, `npm run check`, `npm run check:office3d`, `scripts/check-agent-context.mjs` e verificações JS/DOM do CI verdes. `node --test tests/*.test.mjs` passou com 89 testes. |
| Python 3.12 | 840 testes descobertos, 837 passaram e 3 skips preexistentes de ambiente. Mais 6 testes da fixture de estrutura e 92 de tenants passaram. |
| PostgreSQL 17.5 em memória, PGlite 0.3.14 | Seis migrations e cinco arquivos SQL passaram com Auth fictício. A revisão obsoleta e os replays foram testados. Execução nativa e concorrência entre duas conexões ficaram fora do aceite. |
| Playwright em Chromium e fixture loopback | Convite, Configurações via teclado, adiar, escolha, erro sintético e retry, recarga e troca para empresa somente leitura passaram. |

### Capturas e revisão visual

Os 12 PNGs em [capturas/rodada-01](capturas/rodada-01/) registram Configurações,
as duas perguntas, resumo, erro com foco e modo somente leitura em 1440 × 900
e 390 × 844. O teste conferiu coluna de 560 px no desktop, margem móvel mínima
de 16 px, cartões de pelo menos 64 px, gap de 8 px e ausência de overflow.
Após a primeira inspeção, o resumo passou para o topo de Configurações e o
menu móvel passou a fechar ao trocar de organização nessa área.

Para repetir, inicie `.venv/bin/python scripts/serve-ui-fixture.py --port 4199`.
Rode `node tests/organization-tools.browser.mjs` com `DOERS_BROWSER_MODULE`
apontando para o Playwright instalado e `DOERS_SCREENSHOT_DIR` apontando para
a pasta da rodada. No sandbox do macOS esta execução usou o Chromium headless
já instalado via `DOERS_BROWSER_EXECUTABLE` e `DOERS_BROWSER_SINGLE_PROCESS=1`.

### Decisões e pendências

- A primeira etapa salva ao continuar. Adiar preserva as etapas confirmadas.
  Apps externos ficam pendentes e o resumo oferece um atalho para Integrações.
  OAuth no fluxo, destino, mapeamento e a rota `POST .../verify` ficam para a
  rodada seguinte. A verificação precisa testar leitura e escrita no destino.
- A base presente é `72d0b1a`. `notes/modulos/base/ESTADO.md`, os documentos
  específicos da trilha e avaliações anteriores ainda estavam ausentes.
  Checklist, UX e roteiro derivam do brief, do contrato e do shell deste checkout.
- O próximo lote começa em O-021. A integração deve provar que uma referência
  Composio autorizada para a organização pode ser executada pelo vínculo e
  perfil corretos. A conexão de um perfil jamais serve como autorização implícita
  para outro perfil. Adaptadores nativos das trilhas irmãs entram na integração.
- O sandbox impediu criar o `index.lock` do worktree e a revisão automática
  rejeitou a execução fora dele. Os commits pequenos foram preparados sobre o
  mesmo SHA em uma cópia local de `codex/modulos-onboarding` e empacotados em
  `.local/doers-onboarding-rodada-01.bundle`. O worktree mantém as alterações.

## Rodada 01 · correção

### Implementado

- Recarga mantém a organização autorizada e a saída do pós-convite. O formulário conserva foco durante o salvamento. Integrações abre com a organização, o perfil e as ferramentas da equipe.
- O Steve lateral usa a política de tarefas do turno. Chat comum segue quando a preferência falha. Reuniões e entrevistas dispensam a consulta. Turnos restritos omitem páginas Doers vinculadas.
- A verificação recebe o destino, exige confirmação de escrita e usa a conta Composio autorizada no perfil. O banco valida campos e revisão e guarda um recibo privado. Uma resposta ambígua fica pendente de conferência, com a mesma chave protegendo contra repetição.
- O executor do Office registra operações no Hermes, reconsulta papel e preferência por chamada e usa adaptadores externos no destino autorizado. A integração dos adaptadores nativos fica a cargo das trilhas irmãs.

### Comprovado

| Verificação | Resultado |
| --- | --- |
| Node 24.22.3 e jsdom 31.0.1 do lockfile | Três builds, checks do CI, Office 3D, contexto e DOM passaram. A execução conjunta teve 91 testes aprovados. |
| Python 3.12.13 | 871 testes descobertos, 868 passaram e três skips preexistentes de ambiente. A fixture de estrutura (6) e os testes de tenants (92) também passaram. |
| Chromium e Playwright | Fluxos em 1440 e 390 px com fixture sintética. Cobertura de foco durante o PUT retido, recarga da organização viewer, vínculo revogado, convite, destino sem agente e POST simulado de Slack em perfil nomeado. |
| SQL descartável em PGlite | Sete migrations e seis testes SQL passaram. Cobertura de RLS, papéis restritos de verificação e runtime, destino, revisão, replay e colisão de chave entre perfis. |

O runtime Docker estava indisponível. O PostgreSQL nativo não conseguiu
reservar memória compartilhada no sandbox e a execução escalada foi rejeitada.
A rodada comprovou a SQL em PGlite e a concorrência dos recibos SQLite.
A concorrência PostgreSQL entre sessões e a validação com OAuth, Hermes e
Composio reais continuam pendentes.

### Decisões e pendências

- A verificação usa IDs informados pelo titular e mantém o item ou a mensagem de teste no destino após a confirmação. Descoberta paginada, callback OAuth com conta real e projeção automática da revogação no resumo continuam pendentes.
- A atualização externa de tarefas depende de escrita condicional por revisão. O executor recusa a operação enquanto Notion e ClickUp não oferecem essa condição. A busca de chat percorre páginas do canal estabelecido.
- A ativação exige aplicar a migration e emitir credenciais restritas no procedimento de implantação. O painel recebe DOERS_TOOL_VERIFICATION_TOKEN com a role doers_tool_verifier. O Office recebe DOERS_TOOL_RUNTIME_TOKEN com a role doers_tool_runtime e as claims assinadas organization_id e agent_id do vínculo. O Office usa a URL e a chave publicável do Supabase e seu socket privado de ferramentas. As credenciais ficam no ambiente privado de cada serviço. A validação de perfil continua no Office e no broker.
- A escrita do índice Git do worktree foi bloqueada pelo sandbox, e a escalada foi rejeitada. Os commits foram gravados em uma cópia local de codex/modulos-onboarding sobre o mesmo SHA e preservados em .local/doers-onboarding-correcao-rodada-01.bundle. O worktree original contém o mesmo conteúdo.

## Rodada 02 · 9 de dezembro de 2026

### Implementado

- **O-026–O-030.** O titular escolhe destinos pelo catálogo. Notion lista
  fontes de dados. ClickUp percorre workspace, espaço, pastas e listas.
  Slack lista os canais do workspace da conta. Teams lista times e canais.
  Carregar a próxima página conserva a seleção. Cursores expiram e pertencem
  à organização, ao vínculo, ao perfil, ao ator, à conexão e ao nível do catálogo.
- **O-031–O-034.** Notion lista propriedades compatíveis com os cinco campos
  e exibe as opções da propriedade Situação. O broker confere os tipos antes
  da gravação de teste. O ClickUp usa seu esquema nativo.
- **O-035, O-036 e O-067.** A verificação continua exigindo confirmação explícita
  para gravar no serviço e usa revisão e chave de idempotência. Integrações e a
  consulta por agente conferem a autorização e o acesso atuais no perfil
  selecionado. Configurações apresenta o último registro. Perda de acesso
  orienta nova autorização e verificação. O titular pode trocar o destino.

### Comprovado

| Verificação | Resultado |
| --- | --- |
| Node 24.23.0 e jsdom 31.0.1 | `npm ci` a partir do lockfile, três builds e checks JS/DOM do CI, inclusive `npm run check`, `npm run check:office3d` e `scripts/check-agent-context.mjs`. A execução conjunta com `node --test tests/*.test.mjs` passou com 93 testes. |
| Python 3.12.13 | 878 testes descobertos, 875 passaram e três skips preexistentes de ambiente. Também passaram seis testes da fixture de estrutura e 92 de tenants. |
| PostgreSQL 17.5 descartável, PGlite | Sete migrations e seis arquivos SQL passaram com Auth sintético. |
| Chromium e Playwright | Fixture em loopback, 1440 × 900 e 390 × 844. Seleção e verificação nos quatro provedores, paginação em Slack e Notion, retry da busca e da gravação, escopo de perfil, revogação e regressões de convite e acesso somente leitura. |

A [suíte de navegador](../../../tests/organization-tools.browser.mjs) usa respostas
sintéticas de catálogo, autorização e verificação. Os
[testes Python](../../../backend/test_tool_verification.py) exercitam as rotas
FastAPI e as respostas do Composio no broker, incluindo cursor fora do escopo,
perda de acesso e a leitura usada pelo agente. A
[suíte DOM](../../../tests/organization-tools.dom.test.mjs) cobre foco,
respostas atrasadas de outra fonte de dados e prova de outro perfil.

### Capturas e revisão visual

Os 16 PNGs em [capturas/rodada-02](capturas/rodada-02/) incluem a entrada de
Integrações, os formulários dos quatro provedores, o sucesso, a reconexão e
o resumo da última verificação em Configurações.
O navegador conferiu largura de 560 px no desktop, margem móvel mínima de
16 px, seletores de pelo menos 44 px e ausência de transbordamento. A inspeção
levou a rótulos independentes das opções, à aproximação das opções de situação
do campo correspondente e a botões empilhados no celular para evitar sobreposição
com o atalho flutuante do Steve.

Para reproduzir, inicie `.venv/bin/python scripts/serve-ui-fixture.py --port 4199`.
Rode `node tests/organization-tools.browser.mjs` com `DOERS_BROWSER_MODULE`
apontando para o Playwright instalado e `DOERS_SCREENSHOT_DIR` apontando para
um diretório de saída. No sandbox macOS, a execução usou o Chromium headless
local via `DOERS_BROWSER_EXECUTABLE` e `DOERS_BROWSER_SINGLE_PROCESS=1`.

### Decisões e pendências

- A descoberta consulta somente a conta do ator no perfil ativo. O Teams usa
  os times dos quais a conta é membro direto. No ClickUp, as coleções retornadas
  pela API são paginadas pela Doers. Catálogo e verificação reutilizam o proxy
  Composio. [Notion](https://developers.notion.com/reference/post-search) ·
  [ClickUp](https://developer.clickup.com/reference/getauthorizedteams) ·
  [Slack](https://docs.slack.dev/reference/methods/conversations.list/) ·
  [Microsoft Graph](https://learn.microsoft.com/en-us/graph/api/user-list-joinedteams?view=graph-rest-1.0)
- A conferência da prova registrada lê o destino e verifica a autorização.
  A confirmação de escrita acontece no teste autorizado pelo titular. A prova
  histórica segue registrada quando há revogação ou falha temporária.
- O-032 e O-033 seguem parciais. Faltam identidades atribuíveis, mapeamento de
  valores de situação e opções do ClickUp. OAuth e Composio com conta externa
  real, integração dos adaptadores nativos das trilhas irmãs e atualização
  condicional externa de tarefas continuam pendentes. O runtime Docker estava
  indisponível nesta máquina.
- A base desta rodada foi `eb3e020`. `notes/modulos/base/ESTADO.md` estava
  ausente no checkout. O sandbox recusou gravar `index.lock` e a revisão
  automática rejeitou a execução escalada. Os commits foram preparados na
  mesma branch em uma cópia local e preservados em
  `.local/doers-onboarding-rodada-02.bundle`. O worktree original mantém as
  alterações da rodada.

## Rodada 02 · correção

### Implementado

- A verificação recupera a chave após recarga e exige confirmação para substituir
  uma tentativa incerta. O broker revalida a seleção e a hierarquia, faz o teste
  de leitura, e o painel reconsulta a revisão antes de despachar a gravação.
  A resposta distingue recusa, incerteza e escrita confirmada sem salvar a prova.
- Perda de autorização observada invalida a prova no broker. O executor e
  Integrações exigem nova verificação e Configurações preserva o histórico.
  O estado do Slack usa metadados, cache de 120 s e feedback específico para 429.
- O Teams aceita os dois formatos do Graph. O Slack recupera cursor expirado
  e busca pelo nome em páginas adicionais. O painel mostra a conta quando
  fornecida, identifica o destino na confirmação e devolve foco ao fechar.
- O runtime do Office expõe cinco operações de onboarding. O registro de
  Comunicação nativa usa o adaptador de leitura da trilha Slack quando integrado.
  [Resolução numerada](revisoes/rodada-02.md#resolução) · [Contrato e pendências](PROBLEMAS-CONTRATO.md)

### Comprovado

| Verificação | Resultado |
| --- | --- |
| Node 24.23.0 e jsdom do lockfile | Os três builds, todos os checks JS/DOM do CI, incluindo `npm run check`, `npm run check:office3d` e `node scripts/check-agent-context.mjs`, passaram. `node --test tests/*.test.mjs` passou com 96 testes, incluindo 12 de onboarding. |
| Python 3.12.13 | 894 passaram e três foram pulados em 897 descobertos. A fixture de estrutura passou com seis testes e a suíte de tenants com 92. |
| SQL descartável | PGlite com PostgreSQL 17.5 e Auth sintético aplicou nove migrations e passou sete arquivos de testes, incluindo permissões, escopo, revisão e replay. O teste do Teams falhou com `23514` ao omitir somente a migration de formatos de canal. |
| Chromium em loopback | Onboarding em 1440 e 390 px, incluindo reload com chave incerta, busca e Escape. Passaram os sete roteiros de regressão `workspace-pages`, `task-page-native`, `task-page-clean`, `task-deliveries-review`, `task-pages-flow`, `office-chat-send` e `chat-work-inline`. |
| Comunicação integrada | Quatro testes do adaptador de `76e8821` e um smoke do runtime passaram em fixture com socket Unix e SQLite descartável. O perfil nomeado leu canais e mensagens e o perfil raiz sem acesso foi recusado. |

### Pendências da rodada

- O item 7 segue parcial. Faltam tarefas nativas, busca e mutações na
  Comunicação nativa e atualização condicional de Notion/ClickUp. A autorização
  externa foi simulada, incluindo as respostas de leitura e escrita.
- Docker estava indisponível. O PostgreSQL nativo foi bloqueado pelo sandbox
  ao alocar memória compartilhada e a revisão automática recusou a execução
  escalada. O teste em contêiner e a concorrência entre sessões PostgreSQL
  seguem sem comprovação.
- O sandbox bloqueou o `index.lock` do worktree e a revisão automática
  recusou a escalada. Os commits foram preparados no mesmo branch em um
  clone local a partir de `aa8d92a` e preservados em
  `.local/doers-onboarding-rodada-02-correcao.bundle`. As alterações também
  estão no worktree de desenvolvimento.
