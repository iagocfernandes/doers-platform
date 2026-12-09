---
id: backup-ci
title: Rodar os testes de deploy/backup no CI
scope:
  - .github/workflows/ci.yml
checks:
  - python3 -m unittest discover -s deploy/backup -p 'test_*.py' -v
---
## Contexto

O lote 1 (PR #71, já integrado) criou `deploy/backup/backup.py` e os testes em
`deploy/backup/test_backup.py`, mas o CI (`.github/workflows/ci.yml`) não os
executa. Hoje o CI roda `deploy/tenants` no passo "Check tenant bootstrap and
bounded runtime updates".

## O que fazer

1. Adicionar logo depois desse passo um novo passo, "Check local backups and
   restore verification", que rode
   `python -m unittest discover -s deploy/backup -p 'test_*.py' -v`.
2. Conferir que os testes passam com Python 3.12, a versão do `setup-python`
   do job.

## Critérios de aceite

- O workflow continua sendo YAML válido e o passo novo fica no mesmo job
  `checks`, antes do build da imagem Docker.
- Nenhum outro passo muda.

## Fora do escopo

- Alterar `deploy/backup/` ou os testes.
