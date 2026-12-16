---
id: control-health-local
title: Mostrar "sem broker" em vez de incompatível no health do protocolo de controle
scope:
  - backend/app.py
  - backend/test_service_protocol.py
checks:
  - python3 -m unittest backend.test_service_protocol backend.test_backend -v
---
## Contexto

O lote 1 (PR #70, já integrado) criou `control_protocol_health()` em
`backend/app.py`. Essa função alimenta `GET /api/health` com
`{"control_protocol": {"expected", "found", "compatible"}}`.

Hoje, quando o painel não tem nenhum cliente de controle, `versions` fica vazio
e a função devolve `compatible: false`. Isso acontece no modo local
(`local-read-only`) e numa instalação sem vínculos. O operador lê esse `false`
como "versões diferentes", que é falso: não há broker para comparar.

## O que fazer

1. Sem nenhum cliente de controle, devolver
   `{"expected": CONTROL_PROTOCOL, "found": null, "compatible": null}`.
   `null` significa "não se aplica".
2. Manter igual todo o resto:
   - todos os brokers na versão esperada continua dando `true`;
   - uma divergência conhecida continua dando `false`, com `found` igual à versão divergente;
   - um broker que não responde continua dando `false`, com `found: null`.
3. Testes em `backend/test_service_protocol.py` para os casos "sem broker", "todos
   compatíveis", "divergente" e "broker sem service_info".

## Critérios de aceite

- No modo local, o health mostra `compatible: null`.
- O bloqueio de escrita (`service_version_mismatch`) não muda.
- Toda a suíte de `backend/` continua passando.

## Fora do escopo

- `backend/operations.py`, `backend/broker.py` e frontend.
