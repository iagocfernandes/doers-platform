# 23 · Aproveitar o Hermes em vez de travá-lo

**Proposta de 22/12/2026, a partir do pedido do titular. Vale quando este PR for mesclado.**

## Regra

A Doers cuida de identidade, permissão, painel e evidência. O Hermes cuida de como o agente pensa, aprende e usa ferramentas. Antes de mudar o segundo grupo, responder no PR:

1. O Hermes já resolve isso? Usar o recurso nativo.
2. Qual dano real a restrição evita? "Por precaução" não basta.
3. O que o agente deixa de fazer? Medir antes e depois com o mesmo pedido.
4. Dá para avisar e desfazer em vez de bloquear?

Bloquear antes só quando o efeito não se desfaz ou expõe outra pessoa: envio externo, dinheiro, exclusão, credencial e dado de outra empresa.

## Levantamento

Lido no código e no servidor da Doers em 22/12/2026. As ferramentas foram calculadas pelo Hermes instalado, sem rede e em pasta temporária.

| O que fizemos ou planejamos | Efeito no Hermes | Proposta |
| --- | --- | --- |
| Agente criado pelo painel recebe `api_server: [no_mcp]` (`agent_profiles.py`, `_policy`) e nenhuma Skill | **Piora.** Zero ferramentas no painel, contra 18 com o padrão do Hermes: sem memória, Skills, busca ou web. O Snoop tem 7 conversas, nenhum uso de ferramenta e memória vazia. | Dar um conjunto básico: memória, Skills, busca em sessões, tarefas, web e visão. Terminal e arquivos só com ambiente isolado, porque os perfis dividem o usuário do sistema. |
| Agente de cliente no painel recebe só terminal, arquivos, web e Skills (`bootstrap.py`) | **Piora.** Sem memória, busca em sessões, delegação e integrações MCP. No WhatsApp o mesmo agente tem mais recursos. | Igualar painel e canal, salvo restrição justificada. |
| Código do Hermes alterado: três arquivos substituídos no Steve e ao menos sete ajustes na imagem de clientes | **Atrapalha a atualização.** Em uso, 0.23.1; a versão estável publicada em 20/12/2026 é a 1.0.8. | Listar o que ainda é usado, trocar por recurso nativo ou plugin e ensaiar a atualização. Nenhum ajuste novo no código do Hermes. |
| Conversa do painel proíbe "cron Hermes, lembretes ou outro agendador" (`office_work_proposals.py`) | **Piora.** O agente não oferece a rotina nativa a quem pede algo recorrente. | Tarefa única no gestor da Doers; trabalho recorrente na rotina do Hermes. |
| Assistente lateral: "use somente o contexto da tela" e não use terminal, arquivos ou navegador | **Limita de propósito.** Adequado para configurar; ruim para trabalhar. | Manter só para configuração e encaminhar trabalho para a conversa normal. |
| CON-04, CON-06 e CON-09: aprendizado exige aprovação | **Pioraria.** O Steve alterou Skills 86 vezes em 30 dias. | Aprender por padrão, com histórico, desfazer e trava por Skill, recursos que o Hermes já tem. Aprovação só para regra oficial da empresa. |
| COL-01: conversas privadas entre colegas do mesmo agente | **Risco se resolvido desligando a busca em sessões.** A privacidade é necessária. | Decidir antes de 2B. Comparar perfil por público com filtro por pessoa. |
| Instruções fixas: cerca de 5.500 caracteres por conversa e 9.300 na identidade de agentes novos | **Provável custo pequeno, não medido.** | Medir com e sem, e cortar o que não mudar a resposta. |
| Reconferência de acesso, isolamento por empresa, chave de idempotência, modelo por agente | **Neutro.** Age antes ou em volta da execução. | Manter. |
| Envio externo só com pedido explícito | **Neutro para aprender; evita dano irreversível.** | Manter. |

## Se aceita

- Ajustar CON-04, CON-06 e CON-09 no [PRD](../PRD.md#con-04): aprovação prévia só para regra oficial e Skill travada.
- Ordem: ferramentas dos agentes novos, painel igual ao canal, histórico e trava de Skills, atualização do Hermes.
- Cada item entra em PR próprio, com o mesmo pedido testado antes e depois.
