# PRs fechados na organização de 14/12/2026

Na revisão do planejamento de 14/12/2026, o foco da plataforma passou a ser o agente nos canais do cliente e o painel de controle desse agente (ver o README). Os PRs abaixo foram fechados sem merge. **Os branches continuam no GitHub.** Para retomar um deles, abra um PR novo a partir da `main` atualizada.

| PR | Branch | O que fazia | Por que foi fechado |
| --- | --- | --- | --- |
| #60 | `fix/uniform-integration-cards` | Cards de Integrações com o mesmo tamanho em todas as larguras, com detalhes de autorização num painel próprio. | Ajuste visual parado desde 18/11. Estava empilhado sobre o #59. |
| #61 | `pilot/conversas-fazenda` | Conversas em grupo entre agentes, com delegação de pedidos e entrega vinculada, liberadas por organização. | Fora do núcleo. Funciona como piloto, mas nunca foi verificado com agentes reais. |
| #63 | `feat/organization-assistant-connections` | Claude e Codex autorizados por OAuth para operar os agentes da organização via MCP e API REST. Incluía edição piloto de identidade, aparência e rotinas. | Fora do núcleo, com 4,6 mil linhas paradas desde 21/11 e empilhado sobre o #60. A ideia de operar os agentes por conversa segue no assistente do painel. |
| #64 | `feat/avatar-styles` | Novos estilos de aparência dos avatares: gênero visual, looks, penteados e acessórios. | Avatares e Escritório 3D estão congelados. |
| #65 | `feat/wardrobe-expansion` | Guarda-roupa ampliado: avatares masculino e feminino com catálogos próprios. | Avatares e Escritório 3D estão congelados. |
| #66 | `feat/doers-identity-workspace-release` | Conversas da Doers no estilo canal e revisão de entregas do agente vinculada a tarefas do Trabalho. | Os módulos próprios no estilo Slack e Notion estão congelados. |
| #69 | `claude/modest-dijkstra-we8zmi` | Administração de agentes pelo painel, lotes 1 a 3 do Codex e WhatsApp nativo do Steve do Gustavo. | Substituído por três PRs menores, com o mesmo conteúdo e a `main` atualizada: `claude/bloco-1-admin-agentes`, `claude/bloco-2-infra-release` e `claude/bloco-3-whatsapp-nativo`. |

## Delegação longa ao Codex (`codex-modulos`)

A delegação de 09/12/2026 para módulos com paridade de Notion e Slack e para a escolha de ferramentas no onboarding foi encerrada. O orquestrador parou em 09/12, e todas as trilhas terminaram reprovadas: faltavam 65 itens P0 no Notion e 93 no Slack. Os branches `codex/modulos-base`, `codex/modulos-notion`, `codex/modulos-slack` e `codex/modulos-onboarding` ficam no GitHub como referência. A delegação ao Codex continua só pelo fluxo de `tasks/`.

## PRs fechados em 16/12/2026

Parados desde 18/11. A direção do chat do Steve passou para o assistente do painel (blocos 3 e 4, já na `main`; item 15 das decisões). Os branches continuam no GitHub.

| PR | Branch | O que fazia | Por que foi fechado |
| --- | --- | --- | --- |
| #55 | `fix/hide-steve-context-disclosure` | Escondia o contexto automático da página no chat do Steve. | Rascunho parado; o chat do assistente foi refeito nos blocos 3 e 4. |
| #56 | `feat/supabase-readonly-mcp` | Conectava o Steve ao MCP oficial do Supabase, só leitura. | Empilhado sobre branches que não eram a `main`; fora do núcleo. |
| #57 | `fix/supabase-through-steve` | Iniciava a autorização do Supabase pelo chat do Steve. | Mesma pilha do #56. |
| #58 | `feat/steve-supabase-amr` | Consultas só de leitura a projetos Supabase pelo chat do Steve. | Mesma pilha do #56. |
| #59 | `feat/integration-access-details` | Mostrava permissões nos cards compactos de integração. | Mesma pilha; o #60, que dependia dele, já tinha sido fechado. |

## PRs fechados em 17/12/2026

Fechados na revisão do plano (item 17 das decisões, `docs/PLANO.md`). Os branches continuam no GitHub.

| PR | Branch | O que fazia | Por que foi fechado |
| --- | --- | --- | --- |
| #73 | `codex/tenant-native-whatsapp` | Registro de 09/12 e migração encenada do WhatsApp nativo do Gustavo. | Rascunho cujo conteúdo já entrou pelo #77. O Gustavo já está no modo nativo. |
| #79 | `claude/integra-piloto-gustavo` | Integrava na `main` os 123 commits do piloto do Gustavo (substituía o #67), com 33 mil linhas em 235 arquivos. | Em conflito com a `main` e carregando código de áreas congeladas (PRs #56–#59 e #63–#65). As partes vivas voltam em PRs pequenos quando um marco do plano precisar delas. Antes de reaproveitar, confira no servidor o caminho do socket do gateway, como o PR pedia. |

