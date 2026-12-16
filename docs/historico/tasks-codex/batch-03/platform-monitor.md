---
id: platform-monitor
title: Monitor com alertas por mudança de estado para plataforma, tenants, backups e deploy
scope:
  - deploy/monitor/
checks:
  - python3 -m unittest discover -s deploy/monitor -p 'test_*.py' -v
---
## Contexto

Leia antes `docs/historico/tasks-codex/batch-03/_contract.md`. O `status.json` do deployer descrito
nele é uma das entradas do monitor.

Hoje nada avisa quando o painel cai, um broker para, o backup deixa de rodar ou
um deploy falha. Isso precisa existir antes do primeiro cliente pagante.

O que o monitor pode observar:
- `GET /api/health` do painel, que traz `control_protocol`;
- as units systemd da plataforma e dos tenants (`doers-<slug>.service`);
- o healthcheck do container de cada tenant;
- os backups de `deploy/backup/backup.py`: pastas
  `YYYYMMDDTHHMMSS.ffffffZ/manifest.json` dentro do destino;
- o `status.json` do deployer.

**Regra do AGENTS.md:** não fazer envio externo de mensagens sem pedido
explícito. O canal de alerta, portanto, vem **desligado**: o padrão só registra
no journal, e o envio externo só acontece depois que o administrador configura
um webhook.

## O que fazer

1. `deploy/monitor/monitor.py`, rodado por um timer, com um `Runner`
   injetável para comandos, HTTP, relógio e envio.
   - **Configuração:** `/etc/doers/monitor.json` (ou `--config`),
     root:root 0600, recusada com chaves desconhecidas. Campos:
     - `health_url` e `health_host_header`;
     - `platform_services` (lista);
     - `tenants`: lista de slugs, cada um com unit `doers-<slug>.service` e
       container `doers-<slug>-runtime`;
     - `backup_destination` e `backup_max_age_hours` (padrão 26);
     - `deployer_status`;
     - `disk_paths` e `disk_min_free_percent` (padrão 10);
     - `tls_host` e `tls_min_days` (padrão 14);
     - `notify`: `{"kind": "journal"}` (padrão), ou
       `{"kind": "webhook", "url_file": "<arquivo 0600 com a URL>"}`.
   - **Verificações:** cada uma devolve um id estável, `ok`/`alert` e um
     código curto, nunca conteúdo de cliente:
     - `panel_health`: HTTP 200 e `control_protocol.compatible` diferente de
       `false` (`null` = sem broker = ok);
     - uma `unit_active` para cada unit da plataforma e de tenant;
     - uma `tenant_container_health` para cada tenant, com
       `docker inspect --format '{{.State.Health.Status}}'` == `healthy`;
     - `backup_fresh`: o backup válido mais recente, com manifesto
       `doers-local-backup-v1`, é mais novo que o limite;
     - `deployer`: `failed_needs_operator` ou `rejected` geram alerta;
       `rolled_back` gera alerta uma vez;
     - `disk_free`;
     - `tls_expiry`.
   - **Estado** em `/var/lib/doers-monitor/state.json`, gravado de forma
     atômica:
     - notifica só quando uma verificação muda de `ok` para `alert` ou de
       `alert` para `ok` (alerta e resolução);
     - um alerta que continua aberto é lembrado no máximo a cada 6 h;
     - na primeira execução, alertas já abertos são notificados uma vez.
   - **Envio:**
     - `journal` imprime uma linha JSON por evento no stdout;
     - `webhook` faz POST de JSON `{"host", "check", "state", "code", "since"}`
       com timeout de 10 s e no máximo 3 tentativas;
     - a URL vem do `url_file` e nunca aparece em log;
     - uma falha de envio não derruba a verificação e vira o evento
       `notify_failed`, registrado no journal.
   - **Saída:** `0` sem alertas abertos e `1` com algum alerta aberto. O
     timer não deve tratar o `1` como falha da unit (`SuccessExitStatus=1`).
2. `deploy/monitor/doers-monitor.service` e `doers-monitor.timer` (a cada
   5 min), com hardening:
   - `DynamicUser=no`;
   - um usuário dedicado de exemplo com leitura do status do deployer, dos
     backups e do socket do Docker, documentado como risco no README;
   - `ProtectSystem=strict` e `StateDirectory=doers-monitor`.
3. `deploy/monitor/README.md`:
   - instalação;
   - exemplo de configuração com caminhos fictícios;
   - como ligar o webhook (Telegram, Slack ou similar) sem versionar a URL;
   - a tabela de verificações com o que fazer em cada alerta.
4. Testes em `deploy/monitor/test_monitor.py`:
   - cada verificação em ok e em alerta;
   - `compatible: null` não gera alerta;
   - backup com manifesto inválido é ignorado;
   - transição gera notificação, e o mesmo estado não gera;
   - lembrete a cada 6 h;
   - resolução;
   - webhook com falha vira `notify_failed`;
   - a URL nunca aparece na saída;
   - configuração com permissão errada é recusada;
   - código de saída.

## Critérios de aceite

- Os testes passam com a biblioteca padrão e sem rede.
- Com a configuração padrão, nenhum envio externo acontece.

## Fora do escopo

- `deploy/deployer/`, `deploy/release/`, `deploy/backup/` e `.github/`.
- Escolher ou configurar o canal real de alerta (é decisão do titular).
