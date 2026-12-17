# Inventário do servidor · 17/12/2026

Marco 2 do [PLANO.md](../PLANO.md). Levantamento **só de leitura** da VPS
Hostinger (`doers-vps`, `srv1954243.hstgr.cloud`), feito em 17/12/2026 por
volta das 11h40 UTC. Nada foi alterado. Nenhum segredo foi lido: só nomes de
serviços, comandos de início, imagens, commits e flags públicas.

Este arquivo é uma foto da data. Para saber o estado atual, refaça os comandos
da seção "Como refazer".

## O achado principal: a produção não roda a `main`

| O que está no ar | Commit | De onde vem | Commits fora da `main` |
| --- | --- | --- | --- |
| Painel (container `doers-platform`, `doers.srv1954243.hstgr.cloud`) | `ec63f33`, 27/11 | branch `release/rotina-fazenda` | 135 |
| Serviços do painel no host (`doers-control`, `doers-office`, `doers-provider-office`), via `/srv/doers/platform/app` | `764e25d`, 23/11 | branches do piloto Gustavo (`claude/integra-piloto-gustavo` e outros) | 68 |
| WhatsApp do Steve original (`doers-whatsapp-status`, `doers-whatsapp-native-pairing`) | `284ca5e`, 27/11 | branch `release/rotina-fazenda` | — |
| Runtime do Gustavo (`doers-gustavo-runtime`) | `3a981af`, 04/12 | branches do piloto Gustavo | — |
| Runtime da Fazenda (`doers-fazenda-runtime`, imagem de 16/12) | `68820fc`, 18/11 | `main` | 0 |
| Relay do WhatsApp do Chief (`/usr/local/lib/doers-chief-whatsapp/releases/7644f31e…`) | `7644f31` | `deploy/chief_whatsapp/` (de `8e04ba6`). `relay_service.py` e `doers_chief_whatsapp.py` batem byte a byte; os arquivos `gateway/` e `hermes/` são gerados por `deploy/chief_whatsapp_release.py` | igual ao Git |

Consequência: o que entrou na `main` depois de 23/11, incluindo a
administração dos agentes (#75), não está no ar. O código que está no ar
existe só em branches. O PR #79, que juntava o piloto Gustavo na `main`, foi
fechado em 17/12; o branch `claude/integra-piloto-gustavo` continua no GitHub.

## Serviços `doers-*` e afins

| Serviço | O que faz | Como roda | No repositório? | Estado |
| --- | --- | --- | --- | --- |
| `steve-gateway` | Gateway Hermes do Steve da Doers | host, usuário `steve-staging` | sim (`deploy/steve-gateway.service`) | ativo desde 13/12 |
| `doers-platform` (container, compose em `/srv/doers/platform/compose.yml`) | Painel web | Docker, `restart: unless-stopped`, atrás do Traefik | parcial (`deploy/compose.platform.yml`) | ativo, build de `release/rotina-fazenda` |
| `doers-control` | Broker de controles do Hermes | host, UID 999 | sim | ativo |
| `doers-office` | Ações do assistente e Trabalho | host, UID 999 | sim | ativo |
| `doers-provider-office` | Provedor de IA dos perfis do painel | host, UID 999 | sim | ativo |
| `doers-provider-joao` | Provedor de IA da Fazenda do João | host, usuário `doers-joao` | sim | **em loop**: 115 mil reinícios; falha com `Permission denied` ao entrar em `/srv/doers/platform/app` (o link aponta para a release de 23/11) |
| `doers-gustavo` | Tenant do Gustavo | Docker compose | sim (`deploy/tenants/`) | ativo, WhatsApp nativo |
| `doers-fazenda-routines` | Controles de rotinas da Fazenda do João | Docker, sem rede | não encontrado | ativo |
| `doers-fazenda-runtime` (container) | Runtime Hermes da Fazenda do João | Docker compose em `/srv/doers/agents/81aa4232…/runtime-app` | não encontrado | ativo, imagem de 16/12 |
| `fazenda-lagoa-web` (container) | Site `fazenda-lagoa.srv1954243.hstgr.cloud` | Docker | fora do Git de propósito: o servidor só tem o site compilado (`www/`, 44 MB), sem código-fonte | ativo há 3 semanas |
| `doers-assistant-pilot` | Piloto isolado de gestão por assistente | Docker (`restart: no`, iniciado pela unit) | não encontrado | ativo desde 09/12 |
| `doers-econtabi-control` | "Marina persona control" | Docker | não encontrado | ativo |
| `doers-econtabi-link-guard` | Confere o vínculo da Marina | host, `/srv/doers/tenants/econtabi/release/native_link.py` | não encontrado | ativo |
| `marina-clickup-pilot` (timer) | Rotina de ClickUp da Marina | `docker exec` no Hermes da Hostinger, perfil `econtabi-inbound-agent` | não encontrado | timer ativo |
| `hermes-agent-4jcp` (container, `/docker/hermes-agent-4jcp`) | Hermes de um clique da Hostinger, com perfis `econtabi-inbound-agent` e `econtabi-outbound-agent` | Docker, imagem `ghcr.io/hostinger/hvps-hermes-agent:latest` | não | ativo há 7 semanas |
| `doers-chief-whatsapp-relay` | Leitura do WhatsApp do "Chief" | host, usuário próprio | `deploy/chief_whatsapp/` | ativo |
| `doers-whatsapp-status` | Status do WhatsApp do Steve original | host, UID 999 | sim (`deploy/whatsapp-status.service`) | ativo |
| `doers-whatsapp-native-pairing` | Pareamento nativo do WhatsApp do Steve original | host, UID 999 | não encontrado | ativo |
| `doers-whatsapp-native-activation` (timer) | Ativa o pareamento confirmado | host, root | não encontrado | timer ativo, serviço roda e sai |
| `doers-app-publisher` (timer) | Publicador de apps reutilizáveis | host, root, `/usr/local/libexec/doers-app-publisher.py` | `deploy/publisher/` (cópia, legado) | timer ativo, serviço roda e sai; registro parado em 14/11, recusa pedidos novos. Sai no marco 5 |
| `doers-guided-integrations-f962982e` | Consentimento hospedado de integrações do Steve | Docker | sim (`deploy/doers-guided-integrations@.service`) | ativo, build de `fix/steve-office-gmail` |
| `doers-integration-settings-f962982e` e `-0ada9a8a` | Armazém privado de configurações de integração (Doers e outra organização) | Docker, sem rede | parcial | ativos |

Também na máquina:
- Traefik (`traefik-traefik-1`) nas portas 80 e 443.
- Porta 3000 em `127.0.0.1`: a bridge do WhatsApp do Steve (marco 5).
- Containers parados de antes de 21/11 (`*-before-wardrobe-*`, `*-before-avatar-*`) e um `magical_maxwell` só criado.
- `/srv/doers/platform/releases`: 125 releases, 802 MB. Mais de 60 pastas `rollback-before-*` de novembro.
- `/srv/doers/private-backups`: 671 MB, de novembro.
- Disco: 45 GB usados de 96 GB.
- Último login por SSH registrado em `last`: 09/12.

## Decisões que o inventário pede

Todas decididas pelo titular em 17/12/2026 (item 18 das decisões). Nada foi desligado ainda: cada mudança no servidor espera a janela aprovada.

1. **Qual código é a produção.** Ou a `main` passa a ser publicada (e o que só
   existe nos branches de produção volta para ela antes), ou se aceita por um
   tempo que a produção seja um branch. Sem resolver isso, o deployer
   (marco 4) publicaria uma `main` que não tem parte do que está no ar.
   **Decidido:** a produção passa a ser a `main`. O que está no ar e falta
   nela volta em PRs pequenos antes do deployer; até lá, nenhuma publicação
   nova.
2. **Fazenda do João, Econtabi (Marina), `assistant-pilot` e o Hermes da
   Hostinger.** São pilotos ou clientes que o repositório não descreve. Para
   cada um: continua, e então entra no repositório e no backup, ou é desligado.
   **Decidido:** Fazenda do João continua e entra no repositório e no backup.
   Econtabi (incluindo o Hermes da Hostinger e o `marina-clickup-pilot`) fica
   fora do teste, intocada, fora do deployer e do backup. `assistant-pilot` é
   desligado depois do backup, com os dados guardados.
3. **`doers-provider-joao`.** Está quebrado desde a troca de release de 23/11.
   Se a Fazenda do João continua, precisa de correção; se não, desligar. **Decidido:** corrigir numa janela aprovada. Causa (17/12): o drop-in `90-agent-models.conf`, de 17/11, põe
   `WorkingDirectory=/srv/doers/platform/app`, e a release apontada tem modo
   `0710 root:root`. Correção na [janela do marco 8a](janelas/marco-8a-provider-e-pilot.md).
4. **Limpeza.** Releases antigas, pastas `rollback-before-*` e containers
   parados. Só depois do backup (marco 3). **Decidido.**

## Como refazer

Tudo só leitura, pelo host `doers-vps`:

```bash
systemctl list-units --type=service --all --no-legend --plain | grep -E "doers|steve|whatsapp|hermes"
systemctl list-timers --all --no-legend --plain
sudo docker ps -a --format '{{.Names}} | {{.Image}} | {{.Status}}'
readlink -f /srv/doers/platform/app
sudo docker image inspect <imagem> --format '{{json .Config.Labels}}'
```

E no repositório, para cada commit encontrado:
`git branch -r --contains <commit>` e `git rev-list --count origin/main..<commit>`.
