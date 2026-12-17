# Janela do marco 8b: Steve da Doers em container

Escrito em 17/12/2026. Desenho, decisões e procedimento revisado para o
titular aprovar e executar. Nada aqui foi executado no servidor. **Decisões
D1–D5 aceitas pelo titular em 17/12** (as recomendações abaixo).

Decisão já registrada (item 17 de `docs/decisoes/decisoes-plataforma.md`): o
Steve da Doers vai para container, porque sem isso o uso interno não testa o
caminho dos clientes.

## Como está hoje (leitura de 17/12)

O Steve roda no host como `steve-staging` (uid 999). Seu home Hermes fica em
`/srv/doers/steve` e o runtime em `/srv/doers/steve-runtime`. Sete serviços do
host trabalham sobre esse home:

| Serviço | Papel |
| --- | --- |
| `steve-gateway` | Gateway Hermes do Steve, com a bridge do WhatsApp em `127.0.0.1:3000` |
| `doers-control` | Broker de controle: memória, rotinas, processos e agentes pelo painel |
| `doers-office` | Office: trabalho, aprovações e ferramentas conectadas |
| `doers-provider-office` | Conexão de provedor de IA do Office |
| `doers-whatsapp-status` | Status do WhatsApp do Steve no painel |
| `doers-whatsapp-native-pairing` e `-activation` | Pareamento e ativação do WhatsApp nativo do Steve |
| `doers-chief-whatsapp-relay` | Relay do WhatsApp do Chief (grupo `steve-staging`) |

## Como ficam os clientes

O Gustavo já segue o formato que o Steve vai usar. Um container por organização
(`deploy/tenants/`), com uid próprio a partir de 22000, rede própria e home em
`/srv/doers/tenants/<slug>/home`. Dentro do container, `supervise.py` sobe os
mesmos brokers que o host tem para o Steve: controle, Office, provedor,
integrações e, quando houver, acesso ao WhatsApp. Os sockets ficam em
`/run/doers-<slug>/…`. O painel encontra cada agente pelos sockets do
`agent-bindings.json`.

## O que a mudança faz

1. **Provisionar o tenant `doers`** com `render.py` e `bootstrap.py`, com perfil
   em `deploy/tenants/profiles/doers.json`, uid novo e sub-rede `/24` própria.
2. **Copiar o home do Steve**, sem mover:
   - `/srv/doers/steve` → `/srv/doers/tenants/doers/home`, com `chown` para o
     uid novo;
   - `/srv/doers/steve` fica intacto para o rollback.
3. **WhatsApp.** Levar a sessão atual para o WhatsApp nativo do tenant, como
   foi feito com o Gustavo (`NATIVE-WHATSAPP-MIGRATION.md`), sem pedir QR de
   novo.
4. **Trocar os sockets do Steve no `agent-bindings.json`** pelos do tenant e
   montar `/run/doers-doers` no painel.
5. **Parar no host** `steve-gateway`, `doers-control`, `doers-office`,
   `doers-provider-office` e os três serviços de WhatsApp do Steve. Eles
   ficam desabilitados, não apagados, até a semana de uso passar.
6. **Mudar o deployer.** Hoje ele reinicia os serviços do host a cada
   publicação. Depois disso, a publicação do painel não reinicia nada no host,
   e os tenants seguem `update-runtime.py`. Tanto `services` quanto
   `protected_services` mudam.
7. **Retirar a regra da porta 3000** (marco 6), que deixa de ter função.

## Decisões (aceitas em 17/12)

**D1. Slug e nome.** Recomendado: slug `doers`, usuário `doers-doers`, uid
22003, GID 987. O agente continua "Steve" e a organização continua Doers.

**D2. WhatsApp.** Duas opções:
- recomendado: migrar a sessão atual para o WhatsApp nativo do tenant, como
  no Gustavo, sem novo QR;
- alternativa: parear de novo pelo painel, sem copiar a sessão. É mais simples,
  mas o titular lê o QR e há minutos sem WhatsApp.

**D3. Office e processos em andamento.** Recomendado: fazer a troca com o
Office drenado (sem trabalho em curso), como o deployer já exige. O histórico
de trabalho fica no `actions.sqlite` do host. A pergunta é se o histórico do
Office vai junto para o tenant ou se o tenant começa com Office vazio e o
histórico antigo fica só para consulta. Recomendado: levar o histórico.

**D4. Integrações no privado do titular (relay "Chief").** O
`doers-chief-whatsapp-relay` não é outro agente. Ele dá ao Steve original as
integrações de leitura no privado do titular
(`docs/specs/chief-whatsapp-integrations.md`) e depende de três arquivos do
gateway do Steve, trocados por `deploy/chief_whatsapp_release.py`. Ele só
aceita como par o `MainPID` e o cgroup do `steve-gateway.service` do host.
Manter o gateway antigo ligado só para ele está fora de questão: seriam dois
Steves no mesmo WhatsApp. Opções:
- recomendado: levar a função junto. Os três arquivos entram na imagem do
  tenant `doers`, e o relay passa a conferir o processo do gateway dentro do
  container. Isso exige código novo no relay (identidade do par por
  container, não por unit do host) e testes, antes da janela;
- alternativa: ficar sem essas integrações no privado durante a semana de uso
  e trazê-las de volta depois.

**D5. Ordem.** Recomendado: depois dos marcos 4, 5 e 8a e antes da semana de
uso (marco 9). A semana de uso só conta com o Steve já no container.

## Riscos conhecidos

- **Uid diferente:** todo arquivo do home troca de dono. Um arquivo
  esquecido com uid 999 deixa o Hermes sem permissão de escrita. O
  procedimento confere com `find ! -uid`.
- **Rotinas:** o cron do Hermes passa a rodar no container. As rotinas do
  host não podem disparar junto: o `steve-gateway` do host fica parado.
- **Integrações:** credenciais em `.env` e bindings privados viajam com o home,
  só pelo host e nunca pelo Git.
- **Rollback:** religar os serviços do host e voltar o `agent-bindings.json`.
  O que o Steve fizer no container nesse meio tempo não volta para o home
  antigo.

## O que já está no repositório

- `deploy/tenants/profiles/doers.json`: slug `doers`, uid 22003, sub-rede
  `172.31.242.0/24` e `chief_whatsapp: true`.
- `render.py --tenant doers`: a unit, o compose, o tmpfiles e o firewall. Só o
  compose deste tenant monta a função do Chief: os três arquivos do gateway
  saem da release do Chief em `/usr/local/lib/doers-chief-whatsapp/current`,
  e o socket do relay fica no mesmo caminho do host.
- O relay ganhou `DOERS_CHIEF_GATEWAY=container`. Nesse modo ele aceita como
  par só o gateway iniciado pelo `supervise.py` do container (D4); a
  verificação está descrita e testada em `deploy/test_chief_whatsapp_relay.py`.
  Sem a variável, ele continua conferindo o `steve-gateway` do host.
- Configurações pós-migração:
  - `deploy/deployer/configs/doers-vps-steve-container.json`: a publicação do
    painel só reinicia o provider da Fazenda;
  - `deploy/monitor/configs/doers-vps-steve-container.json`.

## Na janela

**Pré-requisitos:**
- janelas 4, 5, 6, 7 e 8a feitas;
- um backup verificado do dia, com `steve-home` e `steve-linux-home`, e a
  cópia externa do dia;
- o time avisado de 30 a 60 minutos sem Steve;
- Office sem trabalho em curso.

Comandos no `doers-vps`, com `sudo`, a partir do checkout da `main` em
`~/doers-platform`. `T=/srv/doers/tenants/doers`.

### 1. Foto do antes

```bash
docker network ls --format '{{.Name}}' ; ip -4 route | grep 172.31.242 || echo sub-rede-livre
getent passwd 22003 || echo uid-livre
for s in steve-gateway doers-control doers-office doers-provider-office doers-whatsapp-status doers-whatsapp-native-pairing doers-chief-whatsapp-relay; do systemctl show "$s" -p ActiveState -p UnitFileState; done > ~/antes-8b.txt
sudo cp /srv/doers/platform/config/agent-bindings.json ~/agent-bindings.antes.json
sudo cp /srv/doers/platform/compose.yml ~/compose.antes.yml
```

Pelo painel, anote as rotinas do Steve: nome, frequência e ativa ou pausada.

### 2. Gerar o tenant

Siga `deploy/tenants/README.md`, seção "Instalação autorizada no host", com
`--tenant doers`:
- `bootstrap.py --tenant doers --organization-id <Doers> --agent-id <Steve>
  --agent-name Steve`. Ele gera `config/` e um home novo, que o passo 4
  substitui;
- a imagem, com `TENANT_UID=22003`, `TENANT_GID=987` e
  `TENANT_USER=doers-doers`;
- a unit, o tmpfiles e o firewall renderizados.

**Não** habilite a unit ainda. Defina `T=/srv/doers/tenants/doers` nesta sessão.
Antes de parar o Steve, confira com o titular a lista de pessoas e grupos
autorizados. Prepare no host o arquivo privado `/etc/doers/steve-whatsapp.json`
(root, modo 0600) com os campos `people` (lista de telefones internacionais
em texto, ao menos o titular) e `groups` (lista de JIDs de grupos, vazia se
nenhum for autorizado). Use as identidades aprovadas, nunca curingas.
O modo restringe também os remetentes nos grupos e exige menção.
Mantenha o arquivo e os dados da sessão fora do Git.

Com Python 3.12, PyYAML e a imagem local já selecionada em
`config/compose.env`, execute a verificação antes da interrupção:

```bash
sudo test -s /srv/doers/steve/platforms/whatsapp/session/creds.json || exit 1
sudo test ! -e /srv/doers/steve/whatsapp/session || exit 1
STAGE=$(sudo python3 -B deploy/tenants/steve_whatsapp.py --policy /etc/doers/steve-whatsapp.json) || exit 1
test -n "$STAGE" || exit 1
```

O comando monta cópias privadas em `$T/private-updates`, preserva a chave
do servidor de API gerada para o tenant e alinha a política de
`config/runtime.env`, `home/.env` e `home/config.yaml`. As duas flags do
overlay ficam em zero. A imagem é testada em isolamento com dados fictícios.
Qualquer erro interrompe a janela antes do corte. Confirme que o código
do monitor deste PR e `/usr/bin/docker` estarão disponíveis na etapa 8.
Pause os disparos do deployer e aguarde o fim de qualquer publicação antes
de parar os serviços. Registre os timers e paths ativos para restaurá-los.

### 3. Parar o Steve no host

```bash
sudo systemctl stop steve-gateway doers-whatsapp-status doers-whatsapp-native-pairing doers-chief-whatsapp-relay doers-office doers-provider-office doers-control
ss -ltn 'sport = :3000' | tail -n +2 | wc -l      # 0
```

### 4. Copiar o home e os dados do Office (D3)

```bash
sudo rsync -aHAX --delete --numeric-ids /srv/doers/steve/ "$T/home/" || exit 1
sudo rsync -aHAX --delete --numeric-ids /srv/doers/steve-linux-home/ "$T/linux-home/" || exit 1
sudo test -s "$T/home/platforms/whatsapp/session/creds.json" || exit 1
sudo test ! -e "$T/home/whatsapp/session" || exit 1
sudo mkdir -p "$T/home/whatsapp" || exit 1
sudo mv -T "$T/home/platforms/whatsapp/session" "$T/home/whatsapp/session" || exit 1
sudo sqlite3 /srv/doers/platform/office/actions.sqlite ".backup '$T/state/office.sqlite'" || exit 1
sudo sqlite3 /srv/doers/platform/control/audit.sqlite ".backup '$T/state/control.sqlite'" || exit 1
sudo python3 -B deploy/tenants/steve_whatsapp.py --install "$STAGE" || exit 1
```

Se a configuração mudou entre a preparação e a cópia, interrompa a janela,
restaure o serviço do host e refaça a preparação. Os arquivos de sessão
permanecem na cópia do tenant. Aplique o procedimento de reversão se um
passo falhar, considerando apenas as etapas já executadas.

Caminhos do host dentro do home: `config.yaml` e os scripts não podem
apontar para `/srv/doers/steve` ou `/srv/doers/steve-runtime`.

```bash
sudo grep -rIl --exclude-dir=sessions --exclude-dir=whatsapp '/srv/doers/' "$T/home" | head
```

Para cada arquivo listado, troque:
- `/srv/doers/steve/` por `/tenant/home/`;
- `/srv/doers/steve-runtime/source` por `/opt/hermes`;
- `/srv/doers/steve-runtime/tools` por `/opt/tools`.

Use `sed -i` e repita o `grep` até ele sair vazio.

```bash
sudo chown -R 22003:987 "$T/home" "$T/linux-home" "$T/state"
sudo find "$T/home" "$T/linux-home" "$T/state" ! -uid 22003 | head      # vazio
```

### 5. Chief (D4)

1. Monte uma release nova do Chief a partir da `main`. O relay novo precisa do
   modo container. Siga a seção "Build e stage isolados" de
   `docs/specs/chief-whatsapp-integrations.md`.
2. Aponte o link estável:
   `sudo ln -sfn releases/<versão> /usr/local/lib/doers-chief-whatsapp/current`.
3. Instale a release no relay e crie um drop-in para ele:

```bash
sudo install -d /etc/systemd/system/doers-chief-whatsapp-relay.service.d
printf '[Service]\nEnvironment=DOERS_CHIEF_GATEWAY=container\nEnvironment=DOERS_CHIEF_GATEWAY_UID=22003\n' | sudo tee /etc/systemd/system/doers-chief-whatsapp-relay.service.d/50-container.conf
sudo systemctl daemon-reload
```

### 6. Subir o tenant

Verifique os arquivos finais, inclusive as substituições de caminhos,
ainda com o tenant parado. Se falhar, reverta antes de ativar a unit.

```bash
sudo python3 -B deploy/tenants/verify_native_whatsapp.py --tenant doers || exit 1
```

```bash
sudo systemctl start doers-chief-whatsapp-relay
sudo systemctl enable --now doers-doers.service
sudo docker exec doers-doers-runtime /opt/tools/python/bin/python3 -S /opt/platform/deploy/tenants/healthcheck.py && echo saudavel
```

Aguarde o gateway estabilizar, com o Steve do host parado. Use os UUIDs
do passo 2 em `ORG` e `AGENT`. A consulta ao broker exige que a sessão do
Steve esteja conectada e sem QR. Execute com a identidade do painel,
a partir de uma cópia do código que ela possa ler.

```bash
sudo docker exec doers-doers-runtime /opt/tools/python/bin/python3 -S /opt/platform/deploy/tenants/isolation_smoke.py --tenant doers || exit 1
sudo -u '#999' -g '#987' python3 -B deploy/tenants/smoke.py --tenant doers --migrated-steve --organization-id "$ORG" --agent-id "$AGENT" || exit 1
```

Se a sessão não conectar, interrompa a troca e reverta. O teste de QR de
um tenant novo (`whatsapp_smoke.py`) desconecta a conta ao terminar e deve
ficar fora desta janela.

### 7. Ligar o painel no tenant

- No `agent-bindings.json`, troque os sockets do Steve (organização Doers,
  agente Steve) pelos do tenant, no mesmo formato da entrada do Gustavo:
  `/run/doers-doers/control/broker.sock`, `office/broker.sock`,
  `provider/provider.sock` e `integration/broker.sock`.
- No `compose.yml` do painel, acrescente `- /run/doers-doers:/run/doers-doers:ro`.

```bash
sudo docker compose -f /srv/doers/platform/compose.yml up -d --no-deps panel
curl -fsS https://doers.srv1954243.hstgr.cloud/api/health
```

### 8. Host

```bash
sudo systemctl disable steve-gateway doers-whatsapp-status doers-whatsapp-native-pairing doers-control doers-office doers-provider-office
sudo systemctl disable --now doers-loopback-guard
sudo install -o root -g root -m 0600 ~/doers-platform/deploy/deployer/configs/doers-vps-steve-container.json /etc/doers/deployer.json
sudo install -o root -g root -m 0644 ~/doers-platform/deploy/monitor/monitor.py /usr/local/lib/doers-monitor/monitor.py
sudo install -o root -g root -m 0600 ~/doers-platform/deploy/monitor/configs/doers-vps-steve-container.json /etc/doers/monitor.json
```

Nada é apagado: `/srv/doers/steve` e as units continuam no lugar para o
rollback até a semana de uso (marco 9) terminar.

### 9. Conferir

1. No painel: conversa com o Steve, memória, rotinas (iguais à foto do passo
   1), processos, Trabalho com o histórico antigo, Canais e Integrações.
2. Confirme a conexão da sessão existente no painel, sem solicitar QR.
   Pelo WhatsApp, mande uma mensagem ao Steve e veja a resposta. Do seu
   privado, peça algo que use uma integração de leitura (D4).
3. `journalctl -u doers-chief-whatsapp-relay -n 20`, sem
   `integration_access_denied` para o gateway.
4. Inicie `doers-monitor.service` e confira no estado do monitor os itens
   `unit_active:doers-doers.service` e `tenant_container_health:doers` em
   `ok`. O cliente Docker consulta a saúde na inicialização da unit,
   antes de reduzir privilégios. Mantenha a conta do monitor fora do grupo Docker.
5. Confirme que o deployer lê `/srv/doers/tenants/doers/state/office.sqlite`
   em modo de leitura e reconhece `busy_retry` com uma tarefa ativa. Uma falha
   de leitura deve bloquear a publicação. Restaure os disparos anotados no
   passo 2 somente após validar a configuração e confirmar que não há pedidos
   de publicação inesperados.

### 10. Como desfazer

```bash
sudo systemctl disable --now doers-doers.service
sudo rm /etc/systemd/system/doers-chief-whatsapp-relay.service.d/50-container.conf
sudo cp ~/agent-bindings.antes.json /srv/doers/platform/config/agent-bindings.json
sudo cp ~/compose.antes.yml /srv/doers/platform/compose.yml
sudo docker compose -f /srv/doers/platform/compose.yml up -d --no-deps panel
sudo systemctl daemon-reload
sudo systemctl enable --now doers-control doers-office doers-provider-office steve-gateway doers-whatsapp-status doers-whatsapp-native-pairing
sudo systemctl restart doers-chief-whatsapp-relay
sudo systemctl enable --now doers-loopback-guard
```

Depois, reinstale as configurações do deployer e do monitor anteriores, as
dos marcos 5 e 8a. Confira o caminho do Office do host antes de restaurar
os disparos do deployer. Restrinja e remova a cópia temporária da política
em `$T/$STAGE` após a validação ou a reversão, conforme a retenção de segredos. O que o Steve fez no container (memória nova, conversas)
não volta para o home antigo.
