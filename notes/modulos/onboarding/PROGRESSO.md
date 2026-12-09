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
