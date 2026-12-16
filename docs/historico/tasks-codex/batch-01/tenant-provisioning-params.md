---
id: tenant-provisioning-params
title: Parametrizar o provisionamento de clientes em deploy/tenants
scope:
  - deploy/tenants/
checks:
  - python3 -m unittest discover -s deploy/tenants -p 'test_*.py' -v
---
## Contexto

`deploy/tenants/` provisiona o runtime isolado de um cliente (container, rede,
firewall, sockets, unit systemd). Hoje ele foi escrito para um único cliente, o
Gustavo, e os valores estão fixos no código:

- raiz `/srv/doers/tenants/gustavo` (`bootstrap.py`, `smoke.py`, `empty_routines.py`, `update-runtime.py`);
- sockets em `/run/doers-gustavo` (`bootstrap.py`, `smoke.py`, `firewall.sh`, `doers-gustavo.tmpfiles.conf`, `compose.yml`, `update-runtime.py`);
- UID `22001`, GID `987` (`bootstrap.py`, `compose.yml`, `Dockerfile`, `Dockerfile.release`, `empty_routines.py`, `update-runtime.py`);
- sub-rede `172.31.240.0/24`, chain `DOERS-GUSTAVO`, rede `doers-gustavo-private`, container `doers-gustavo-runtime`, unit `doers-gustavo.service`, imagem base `doers-gustavo-runtime:20261116-v6`.

O Gustavo está em produção. Nada do que roda hoje para ele pode mudar de comportamento.

## O que fazer

1. Criar `deploy/tenants/tenant_profile.py` com um perfil de cliente **sem segredos**:
   `slug` (`^[a-z][a-z0-9-]{1,30}$`), `uid`, `gid`, `subnet` (/24 privada dentro de
   `172.31.0.0/16`), `base_image`. Derivar dele: raiz `/srv/doers/tenants/<slug>`,
   sockets `/run/doers-<slug>`, chain `DOERS-<SLUG>`, rede `doers-<slug>-private`,
   container `doers-<slug>-runtime`, unit `doers-<slug>.service`. Validar tudo e
   recusar UID < 20000, GID diferente de 987 e sub-redes fora da faixa.
2. Guardar o perfil do Gustavo em `deploy/tenants/profiles/gustavo.json` com os
   valores atuais.
3. Criar `deploy/tenants/render.py`: gera `compose.yml`, `firewall.sh`, o
   `tmpfiles.conf` e a unit a partir de um perfil, num diretório de saída, sem
   executar nada no host. Recusar sobrescrever arquivo existente sem `--force`.
4. Fazer `bootstrap.py`, `smoke.py`, `empty_routines.py` e `update-runtime.py`
   aceitarem `--tenant <slug>` (lendo `profiles/<slug>.json`). O padrão continua
   `gustavo`, para que os comandos documentados hoje funcionem iguais.
5. Recusar dois perfis com o mesmo UID, a mesma sub-rede ou o mesmo slug
   (função de verificação sobre `profiles/*.json`).
6. Atualizar `deploy/tenants/README.md` com o passo a passo para um cliente novo.

## Critérios de aceite

- Teste que renderiza o perfil `gustavo` e compara **byte a byte** com os
  arquivos atuais (`compose.yml`, `firewall.sh`, `doers-gustavo.tmpfiles.conf`,
  `doers-gustavo.service`). Se algum byte mudar, ajuste o template, não o arquivo.
- Teste com um segundo perfil fictício (`slug: exemplo`, UID 22002, sub-rede
  `172.31.241.0/24`) mostrando que nenhum valor do Gustavo aparece na saída.
- Testes de recusa: slug inválido, UID baixo, sub-rede fora da faixa, UID ou
  sub-rede repetidos, sobrescrita sem `--force`.
- Todos os testes existentes de `deploy/tenants/` continuam passando.

## Fora do escopo

- Executar qualquer coisa como root, iptables, docker ou systemd.
- Mudar os Dockerfiles além de receber UID e GID por `ARG` com os valores atuais como padrão.
- Criar clientes reais, IDs de organização ou bindings.
- Alterar o CI (diga no relatório se algum teste novo precisa entrar nele).
