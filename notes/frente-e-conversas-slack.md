# Frente E · Conversas e Slack

Base: `0b45ac698b2f19f874ec6057fc0d92243824d323`. O fluxo de revisão existente associa entrega a run e perfil, registra versões, decisões e participantes e mantém a conversa de origem privada. `backend.test_office_reviews` exercita entrega, pedido de ajuste, nova versão, aprovação, reabertura e acesso dos participantes.

A prova Slack usa `OfficeActions`, SQLite e a interface de runs nativa com `FakeNative`; apenas capacidade e transporte são fixtures. Um evento autorizado cria uma conversa e um run para o perfil explícito; a resposta simulada usa o canal e a thread raiz do evento. Ingresso e run são transacionais; replay e concorrência não criam outro run. Falha ou confirmação perdida no transporte deixa o envio como `uncertain`, sem repetição automática. Outro destino ou participante é recusado. Os testes também cobrem revogação e limites. Não houve comunicação externa.

## Dependências para integração

- A frente C (`1c7a4ac`, candidata `cb12609`) ainda retorna `integration_context_unsupported` e nenhuma ação no contexto `slack`. Registrar o executor e ligar o adaptador de capacidade ao contrato `integration_action_capabilities`, com organização, agente, perfil e ator autenticados e conta efetiva. A autorização booleana da fixture não é a consulta real de C.
- Ainda não existem neste incremento verificação de assinatura e recepção dos eventos Slack, resolução segura do vínculo/ator, configuração administrativa de destino, nem transporte Slack real. Não habilitar bindings até conectar essas fronteiras e validar autorização, escopos, revogação, participantes e idempotência reais. Conciliação de envio incerto exige operação humana; não reenviar automaticamente.
- Integrar a identidade da frente A e os perfis Hermes efetivos. A execução local usa o perfil explícito na interface Office/Hermes simulada; não prova o perfil ou a sessão instalados no Steve. O piloto de grupos continua separado: esta fatia não integra sua interface ou delegação de grupo.
- Na mesma versão integrada e após coordenação no chat principal, ensaiar no Steve da Doers com canal autorizado: pedido, resposta na thread correta, seguimento, revogação, reinício e ausência de duplicata. Conferir também entrega, ajuste, aprovação, autoria, acesso dos participantes e versões após reabrir a conversa.

## Reproduzir

```sh
python -m unittest backend.test_slack_team_channels backend.test_office_reviews -v
python -m unittest discover -s backend -t . -p 'test_*.py'
npm run check:shared-communications
```

O limite local é 4.000 caracteres por entrada e saída (saída longa é truncada), 64 KiB por evento, 10.000 eventos por destino e os limites já existentes do Office (100 conversas por ator, 200 mensagens por conversa e 12 runs ativos). Os limites e a estratégia de retenção precisam ser revistos antes de uma operação contínua.
