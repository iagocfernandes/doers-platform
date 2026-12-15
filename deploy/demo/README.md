# Dados de demonstração · operação TDE

`operacao-tde.json` tem um projeto, 8 tarefas e uma página de demonstração com uma
rotina semanal de operação (o exemplo é a operação da Todo Dia Energia). O conteúdo vem dos projetos reais da TDE que já estão
no workspace da Doers (roteamento semanal Sendflow, Brand Brain, copy e campanhas,
planejamento de CRM). Tudo leva o prefixo "Demo" para ser fácil de achar e arquivar.

Homologado na organização Doers em 13/12/2026.

## Como carregar

1. Entrar no painel como owner ou operator da organização.
2. No console do navegador, colar `carregar-demo.js` e os dados, e chamar
   `await carregarDemo(dados, {organizationId, agentId})`.

As chaves de idempotência são fixas: repetir devolve os mesmos itens. O carregador só
cria registros; não executa nem agenda tarefas.

## Carregado na Doers em 12/12/2026

Steve da Doers (`ba3b1d33-14d9-4b60-b155-5f915c1dc08c`):

- Projeto `Demo · Operação TDE` (`b6ae7051-7386-43f3-80bd-48b8d506b178`).
- 8 tarefas: 4 a fazer, 2 em andamento, 1 para revisar, 1 concluída.
- Página `Demo · TDE — Visão geral da operação` (`ed5f2182-e817-4553-bb97-c3cc2a4672a8`).

Conferido no painel: tabela, quadro e página. Uma segunda chamada devolveu o mesmo
projeto; o total ficou em 14 tarefas (6 que já existiam + 8 de demo).

## Todo Dia Energia: removida em 13/12/2026

O demo chegou a ser carregado numa cópia do Tobi montada na VPS da Doers. O Tobi real
roda na DigitalOcean da própria TDE, já com provedor e WhatsApp, então a cópia, a
organização `todo-dia-energia` no Supabase, os serviços `doers-tde*` e os scripts que
os criavam foram apagados. O foco é a organização Doers.
