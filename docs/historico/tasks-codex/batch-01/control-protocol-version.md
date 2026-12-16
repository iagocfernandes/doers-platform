---
id: control-protocol-version
title: Conferir a versão do protocolo entre o painel e o broker de controle antes de escrever
scope:
  - backend/service_protocol.py
  - backend/test_service_protocol.py
  - backend/broker.py
  - backend/operations.py
  - backend/app.py
checks:
  - python3 -m unittest backend.test_service_protocol backend.test_controls backend.test_agent_admin -v
---
## Contexto

O painel (`backend/app.py`) fala com o broker de controle (`backend/broker.py`)
por socket Unix, uma requisição JSON por linha (`OperationClient` em
`backend/operations.py`, `serve()` em `backend/broker.py`). Os dois são
publicados separadamente: a imagem do painel e a unit systemd do broker. Se só
um for atualizado, o painel pode mandar um verbo ou um formato que o broker
antigo não entende. Hoje isso só aparece como erro genérico.

## O que fazer

1. `backend/service_protocol.py`: constante `CONTROL_PROTOCOL = 1` e a lista dos
   verbos de escrita do broker de controle (`mutate`, `memory_mutate`,
   `memory_add`, `memory_remove`, `routine_create`, `routine_remove`,
   `process_activation` e os `profiles_*` de escrita).
2. Broker: novo verbo `service_info` que não exige organização nem agente e
   devolve `{"service": "control", "protocol": CONTROL_PROTOCOL, "operations": [...]}`
   com os verbos suportados, sem dados de cliente. Ele tem de passar pela mesma
   checagem de `SO_PEERCRED` de `serve()`.
3. `OperationClient.service_info()` com cache por processo (renovado após 60 s ou
   após um erro de conexão).
4. Antes de cada **escrita** do painel no broker de controle, conferir o
   protocolo. Se for diferente, ou se o broker não conhecer `service_info`
   (broker antigo), responder `503` com o código `service_version_mismatch` e a
   mensagem "O painel e o serviço de controle estão em versões diferentes.
   Conclua a publicação antes de alterar." **Leituras continuam funcionando.**
5. Expor o resultado em `GET /api/health` como
   `{"control_protocol": {"expected": 1, "found": N|null, "compatible": bool}}`,
   sem dados de cliente.

## Critérios de aceite

- Testes: broker responde `service_info` sem binding; painel com protocolo igual
  escreve normalmente; protocolo diferente bloqueia escrita com 503 e mantém
  leitura; broker sem `service_info` é tratado como incompatível só para escrita;
  cache renova após erro.
- Todos os testes existentes de `backend/` continuam passando, em especial
  `test_controls`, `test_agent_admin` e `test_backend`.

## Fora do escopo

- Os brokers de Office, provedor e integrações (ficam para outra tarefa).
- Mudar o formato das mensagens existentes.
- Frontend (`dist/`); a mensagem de erro já é exibida pelo tratamento atual.
