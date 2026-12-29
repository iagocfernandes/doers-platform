# Documentação da plataforma Doers

## Por onde começar

- **[PRD](PRD.md):** para quem construímos, qual resultado cada requisito exige e como comprová-lo. Use o ID para chegar ao requisito, por exemplo [IA-02](PRD.md#ia-02).
- **[Plano](PLANO.md):** ordem de execução, estado das etapas, critérios de saída e travas de publicação. Os marcos antigos estão no [histórico](historico/plano-operacional-20261217.md).
- **[Contribuição](../CONTRIBUTING.md):** como ligar o requisito à tarefa, ao PR e à evidência de aceite.

## Documentos de apoio

| Pasta | O que guarda | Pode confiar como estado atual? |
| --- | --- | --- |
| [decisoes/](decisoes/) | Decisões que estão valendo | Sim. Uma decisão nova é registrada aqui. |
| [operacao/](operacao/) | Como publicar, configurar e operar cada parte | Os procedimentos, sim. Números de testes, PIDs e imagens valem para a data da nota. |
| [specs/](specs/) | Como cada feature funciona e quais contratos ela segue | Sim, para a feature descrita. Confira no código antes de mudar. |
| [historico/](historico/) | Pesquisas, changelog, evidências e planos antigos | Não. É registro do que se pensou e fez na época. |

A [decisão 20](decisoes/20-nucleo-modular.md) distingue o núcleo dos módulos adiados.
A [decisão 21](decisoes/21-governanca-conhecimento.md) explica por que o conhecimento compartilhado e as integrações exigem supervisão humana antes da automação.
A [decisão 22](decisoes/22-mandato-cto.md) delega ao Steve, como CTO, merge, publicação e operação dentro do plano acordado com o titular.
A [decisão 23](decisoes/23-aproveitar-o-hermes.md) define a estrutura do produto: agentes Hermes, painel multiplayer e hospedagem da Doers.
A [decisão 24](decisoes/24-agente-da-empresa.md) limita a plataforma ao agente da empresa por enquanto e desenha a área Conhecimento.
A [decisão 25](decisoes/25-experiencia-do-painel.md) define a experiência do painel: Conversas como base, ordem das entregas e quem vê cada conversa.
A [decisão 26](decisoes/26-conversas-e-canais.md) separa as conversas privadas, com várias sessões por agente, dos canais da equipe com tópicos.

Para entender o repositório como um todo, comece pelo [README](../README.md) (mapa das pastas) e pelo [ARQUITETURA.md](../ARQUITETURA.md) (componentes e glossário).

## decisoes/

- [decisoes-plataforma.md](decisoes/decisoes-plataforma.md): registro numerado das decisões de produto e arquitetura, com o que foi implementado e comprovado.
- [prs-arquivados.md](decisoes/prs-arquivados.md): PRs fechados sem merge, o que cada um fazia e onde está o branch.

## operacao/

- [inventario-servidor.md](operacao/inventario-servidor.md): o que roda na VPS em 17/12/2026, de qual commit e se está no repositório.
- [hermes-agent-admin.md](operacao/hermes-agent-admin.md): administração dos agentes Hermes pelo painel e roteiro de homologação no servidor.
- [reconferencia-de-acesso.md](operacao/reconferencia-de-acesso.md): o que acontece com trabalho já aprovado quando alguém perde o acesso, e como ligar.
- [tenant-integrations.md](operacao/tenant-integrations.md): integrações por organização e agente. Leia antes de habilitar Composio.
- [guided-integrations-service.md](operacao/guided-integrations-service.md): autorização hospedada sem runtime nativo.
- [integration-configurations-local.md](operacao/integration-configurations-local.md): configuração local de integrações para revisão.
- [whatsapp-access-rollout.md](operacao/whatsapp-access-rollout.md): permissões do WhatsApp aplicadas sem reiniciar o gateway.
- [legacy-whatsapp-status.md](operacao/legacy-whatsapp-status.md): estado do WhatsApp já conectado no Steve original.
- [rotinas-gustavo-nativas.md](operacao/rotinas-gustavo-nativas.md): rotinas nativas do Steve do Gustavo (rascunho para aprovação).
- [provider-connections-rollout.md](operacao/provider-connections-rollout.md): assinatura ChatGPT e chave de API (publicação de 13/11).
- [work-manager-rollout.md](operacao/work-manager-rollout.md): Trabalho, com projetos, tarefas e execução agendada.
- [task-pages-rollout.md](operacao/task-pages-rollout.md): primeira versão das páginas de tarefa.
- [office-rollout.md](operacao/office-rollout.md): implantação e aceite do Office real (11/11).
- [call-improvements-rollout.md](operacao/call-improvements-rollout.md): melhorias da call (publicação de 14/11).
- [office-3d-rollout.md](operacao/office-3d-rollout.md): sede em 3D (14/11). **Congelado.**

## specs/

- [guia-de-interface.md](specs/guia-de-interface.md): cores, tamanhos, textos e critérios de aceite de cada tela. Leia antes de mudar o visual.
- [agent-access-design.md](specs/agent-access-design.md): permissões e comportamento do Steve.
- [agent-communication-baseline.md](specs/agent-communication-baseline.md): base de comunicação dos perfis novos.
- [guided-agent-creation.md](specs/guided-agent-creation.md): Steve como assistente contextual do painel.
- [work-manager-default.md](specs/work-manager-default.md): gestor padrão nos chats do app.
- [organization-work-sharing.md](specs/organization-work-sharing.md): Trabalho compartilhado pela organização.
- [organization-logo.md](specs/organization-logo.md): foto da organização.
- [task-page-blocks.md](specs/task-page-blocks.md): contrato da página nativa de tarefa.
- [formatos-de-pagina.md](specs/formatos-de-pagina.md): links, sublinhado e cores aceitos em páginas e tarefas, e os blocos das páginas.
- [gestos-das-paginas.md](specs/gestos-das-paginas.md): alça, arrastar, menus, atalhos e blocos que mudam de página no Work.
- [espaco-de-trabalho-paridade-notion.md](specs/espaco-de-trabalho-paridade-notion.md): plano, medidas e escopo da versão final do Work.
- [organizacao-do-work.md](specs/organizacao-do-work.md): home, favoritos, lixeira, busca e quem vê.
- [task-page-clean-layout.md](specs/task-page-clean-layout.md): layout da página de tarefa.
- [task-autosave.md](specs/task-autosave.md): salvamento automático de tarefas.
- [task-deliveries-review.md](specs/task-deliveries-review.md): entregas e revisão dentro da tarefa.
- [work-comment-mentions.md](specs/work-comment-mentions.md): menções nos comentários de tarefas.
- [integration-brand-assets.md](specs/integration-brand-assets.md): ícones locais de integrações.
- [circular-agent-portraits.md](specs/circular-agent-portraits.md): retratos 3D circulares dos agentes. **Congelado.**
- [office-contextual-hints.md](specs/office-contextual-hints.md): indicações contextuais no escritório. **Congelado.**
- [office-exterior-lights.md](specs/office-exterior-lights.md): luzes externas do Office. **Congelado.**
- [office-resource-windows.md](specs/office-resource-windows.md): objetos do escritório. **Congelado.**
- [office-wayfinding-seated.md](specs/office-wayfinding-seated.md): identificação dos recursos e postura de trabalho. **Congelado.**

## historico/

- [plano-operacional-20261217.md](historico/plano-operacional-20261217.md): plano anterior de 17/12/2026, com marcos, pendências do titular e pontos de controle. Não é fila de execução.
- [CHANGELOG.md](historico/CHANGELOG.md): publicações de novembro de 2026, que antes ficavam no README.
- [pesquisas/](historico/pesquisas/): pesquisas datadas de novembro (avatares, guarda-roupa, chat, direção do 3D, presença no escritório, referência de página de tarefa).
- [evidencias/](historico/evidencias/): capturas e relatórios de browser citados pelas specs.
- [tasks-codex/](historico/tasks-codex/README.md): lotes 01 a 04 delegados ao Codex em dezembro. O script que os rodava está na tag `congelado-2026-12`.
- [planos-2026-12/](historico/planos-2026-12/): planos de configuração de agentes e de integração com o Hermes (07 e 08/12), que ficavam fora do repositório. Os links internos apontam para outro projeto.
