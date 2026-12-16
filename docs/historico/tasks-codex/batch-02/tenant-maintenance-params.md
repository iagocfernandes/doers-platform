---
id: tenant-maintenance-params
title: Terminar a parametrização por cliente em deploy/tenants (usuário Linux e scripts de manutenção)
scope:
  - deploy/tenants/
checks:
  - python3 -m unittest discover -s deploy/tenants -p 'test_*.py' -v
---
## Contexto

O lote 1 (PR #72, já integrado) criou `deploy/tenants/tenant_profile.py`
(`TenantProfile`, `load_profile`, `add_tenant_argument`), o perfil
`profiles/gustavo.json` e `render.py`. Também levou `--tenant` para
`bootstrap.py`, `smoke.py`, `empty_routines.py` e `update-runtime.py`.

A revisão encontrou pontos que ainda só servem ao Gustavo:

- `Dockerfile` e `Dockerfile.release` criam o usuário Linux com o nome fixo
  `doers-gustavo`, mesmo quando recebem outro `TENANT_UID`.
- Scripts de manutenção com valores fixos:
  - `config_reload.py`: `SERVICE`, `CONTAINER`, o prefixo de imagem
    `doers-gustavo-runtime:` e o rótulo `doers-gustavo-maint-reload-`;
  - `transport_update.py`: `SOCKET_ROOT`, `CONTAINER`, o rótulo
    `doers-gustavo-maint-`, `systemctl restart doers-gustavo.service` e o
    prefixo de imagem;
  - `enroll_whatsapp_access.py`: o prefixo de imagem e `/run/doers-gustavo/access`;
  - `whatsapp_smoke.py`: `/run/doers-gustavo/integration/broker.sock`.

O Gustavo está em produção. Nada do que roda hoje para ele pode mudar de
comportamento.

## O que fazer

1. Dockerfiles: adicionar `ARG TENANT_USER=doers-gustavo` e usá-lo no lugar do
   nome fixo. Em `update-runtime.py`, passar
   `--build-arg TENANT_USER=doers-<slug>` junto com UID e GID, e cobrir isso em
   `test_update_runtime.py`.
2. Fazer os quatro scripts acima aceitarem `--tenant <slug>`, com `gustavo`
   como padrão, e derivarem esses valores de `TenantProfile`. Se o perfil não
   tiver uma propriedade necessária, adicioná-la (por exemplo, o prefixo de
   imagem `doers-<slug>-runtime`).
3. Um slug desconhecido deve falhar e nunca cair no Gustavo.
4. Testes, sem tocar no host: para cada script, o padrão produz exatamente os
   valores atuais do Gustavo, e um perfil de exemplo (`exemplo`, UID 22002,
   sub-rede `172.31.241.0/24`) não contém `gustavo`, `22001` nem
   `172.31.240.0/24`.
5. Atualizar `deploy/tenants/README.md` (e os `.md` de manutenção que citam
   esses comandos) com `--tenant`.

## Critérios de aceite

- O teste byte a byte do render do Gustavo continua passando.
- Os comandos documentados hoje, sem `--tenant`, funcionam iguais.
- `grep -rn "doers-gustavo\|/srv/doers/tenants/gustavo\|22001"` em arquivos
  `.py` e `Dockerfile*` de `deploy/tenants/` (fora de testes e de
  `profiles/gustavo.json`) só encontra padrões documentados como default.
- Toda a suíte de `deploy/tenants` passa.

## Fora do escopo

- Executar `docker`, `systemctl`, `nft` ou `iptables`, ou qualquer coisa no host.
- Mudar `evidence-*.json` e as fixtures de overlays.
- Alterar os arquivos renderizados do Gustavo (`compose.yml`, `firewall.sh`,
  unit e tmpfiles).
