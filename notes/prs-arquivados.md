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

## Integração do piloto do Gustavo · 16/12/2026

O #67 (`gustavo/conexoes-composio-whatsapp`) foi substituído pelo PR `claude/integra-piloto-gustavo`, que traz para a `main` a linha inteira `gustavo/rotina-da-manha` mais os commits do #67 (ver o item 16 de `notes/decisoes-plataforma.md`). Essa linha já continha os PRs #56, #57, #58 e #59. Depois do merge, eles podem ser fechados como incorporados. O código dos #63, #64 e #65, fechados em 14/12, também entra por essa linha. As áreas de avatares e de assistentes externos continuam congeladas.

## Delegação longa ao Codex (`codex-modulos`)

A delegação de 09/12/2026 para módulos com paridade de Notion e Slack e para a escolha de ferramentas no onboarding foi encerrada. O orquestrador parou em 09/12, e todas as trilhas terminaram reprovadas: faltavam 65 itens P0 no Notion e 93 no Slack. Os branches `codex/modulos-base`, `codex/modulos-notion`, `codex/modulos-slack` e `codex/modulos-onboarding` ficam no GitHub como referência. A delegação ao Codex continua só pelo fluxo de `tasks/`.
