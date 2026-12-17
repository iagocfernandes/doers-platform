# Janela do marco 5: deployer, primeira publicação da `main` e monitor

Procedimento revisado para o titular aprovar e executar (ou autorizar a
execução). Escrito em 17/12/2026. Nada aqui foi executado no servidor.

**Pré-requisito:** janela do marco 4 concluída, com uma restauração verificada
fora do servidor. A primeira publicação troca o código do painel e dos
serviços do host, que hoje rodam `ec63f33` e `764e25d`.

**O que muda no servidor:**
- O publicador legado é desligado (`doers-app-publisher.timer`). O código e o
  histórico ficam preservados.
- O deployer é instalado: grupo `doers-deploy`, `/srv/doers/platform/deployer`,
  `/usr/local/libexec/doers-deployer.py`, `/etc/doers/deployer.json` e as
  units `doers-deployer.{service,path,timer}`.
- A unit `doers-office.service` é trocada pela da `main`, que cria
  `/run/doers-office-tools`.
- A primeira publicação reinicia `doers-control`, `doers-office` e
  `doers-provider-office` e troca a imagem do painel. O `doers-provider-joao` entra na lista só na janela do marco 8a:
  na primeira publicação, a configuração vai sem ele (passo 4).
- Os serviços protegidos não são reiniciados: Steve, Gustavo, WhatsApp do
  Steve, Chief e rotinas da Fazenda.
- O monitor é instalado: conta `doers-monitor`, `/usr/local/lib/doers-monitor`,
  `/etc/doers/monitor.json` e as units `doers-monitor.{service,timer}`.

## Antes da janela (titular, fora do servidor)

1. **Commit a publicar.** Escolha o commit da `main` cujo workflow
   **Platform Release** passou e baixe o manifesto:
   ```bash
   gh run list --workflow release.yml --branch main --limit 5
   gh run download <RUN_ID> --name release-<COMMIT> --dir ~/release-<COMMIT>
   ```
2. **Leitura do GHCR.** Crie um token clássico só com `read:packages`, com
   validade curta e renovação anotada. Ele é usado uma vez, no `docker login`
   do root, e não passa pelo chat.
3. **Canal de alertas.** O monitor faz POST de JSON genérico. Sugestão
   simples: um tópico do ntfy com nome aleatório e longo
   (`https://ntfy.sh/<nome-aleatório>`), mais o app ntfy no celular. Os
   alertas não levam segredos; o nome do tópico funciona como senha.
4. **Avise o time:** durante a janela não se usa Office nem Trabalho no
   painel.

## Na janela

Comandos no `doers-vps`, com `sudo`. Troque `COMMIT` pelo hash escolhido.
Tenha o checkout da `main` nesse commit em `~/doers-platform`.

### 1. Foto do antes (só leitura)

```bash
readlink /srv/doers/platform/app | tee ~/antes-app.txt
sudo grep -n 'image:' /srv/doers/platform/compose.yml | tee ~/antes-image.txt
for s in doers-control doers-office doers-provider-office steve-gateway doers-gustavo doers-whatsapp-status doers-whatsapp-native-pairing doers-chief-whatsapp-relay doers-fazenda-routines; do systemctl show "$s" -p MainPID -p NRestarts -p ActiveState; done > ~/antes-deployer.txt
curl -fsS https://doers.srv1954243.hstgr.cloud/api/health | tee ~/antes-health.json
systemctl is-enabled doers-app-publisher.timer doers-panel-publisher.path 2>&1
```

### 2. Desligar o publicador legado

```bash
sudo systemctl disable --now doers-app-publisher.timer
systemctl is-active doers-app-publisher.service doers-app-publisher.timer
# Se a unit antiga ainda existir e estiver habilitada:
sudo systemctl disable --now doers-panel-publisher.path 2>/dev/null || true
```

O código fica em `/usr/local/libexec/doers-app-publisher.py` e a cópia está em
`deploy/publisher/`.

### 3. Conferir o compose

O deployer reescreve só a linha `image:` do serviço `panel`.

```bash
sudo grep -c '^\s*image:' /srv/doers/platform/compose.yml        # deve ser 1
sudo diff <(sudo sed '/image:/d' /srv/doers/platform/compose.yml) <(sed '/image:/d' ~/doers-platform/deploy/compose.platform.yml)
```

Pare se houver mais de uma linha `image:`. O deployer só reescreve essa
linha. O resto do arquivo do servidor continua valendo, então diferenças de
volumes ou sockets não bloqueiam a publicação. Exemplo: a montagem de
`/run/doers-gustavo`, que o painel usa para falar com o Steve do Gustavo e
que o modelo da `main` não traz. Copie o `diff` para o chat: o agente leva
essas diferenças para `deploy/compose.platform.yml` num PR depois da janela.

### 4. Instalar o deployer

```bash
sudo groupadd --system doers-deploy 2>/dev/null || true
sudo usermod -aG doers-deploy "$USER"          # quem vai depositar pedidos
sudo install -d -o root -g root -m 0755 /srv/doers/platform/deployer /srv/doers/platform/deployer/mirror.git
sudo install -d -o root -g doers-deploy -m 3770 /srv/doers/platform/deployer/requests
sudo install -d -o root -g root -m 0700 /srv/doers/platform/deployer/private /etc/doers
sudo install -o root -g root -m 0755 ~/doers-platform/deploy/deployer/deployer.py /usr/local/libexec/doers-deployer.py
# Sem o doers-provider-joao, que está em loop até a janela do marco 8a:
python3 -c "import json,sys; d=json.load(open(sys.argv[1])); d['services'].remove('doers-provider-joao.service'); print(json.dumps(d, indent=2))" \
  ~/doers-platform/deploy/deployer/configs/doers-vps.json > ~/deployer.json
sudo install -o root -g root -m 0600 ~/deployer.json /etc/doers/deployer.json && rm ~/deployer.json
sudo install -o root -g root -m 0644 ~/doers-platform/deploy/deployer/doers-deployer.{service,path,timer} /etc/systemd/system/
```

**Mirror com chave só de leitura.**

```bash
sudo ssh-keygen -t ed25519 -N '' -C doers-deployer-mirror -f /srv/doers/platform/deployer/private/git-deploy-key
sudo chmod 0400 /srv/doers/platform/deployer/private/git-deploy-key
sudo cat /srv/doers/platform/deployer/private/git-deploy-key.pub
```

O titular cadastra essa chave pública em GitHub → `doers-platform` →
Settings → Deploy keys, **sem** "Allow write access".

```bash
ssh-keyscan -t ed25519 github.com 2>/dev/null | sudo tee /srv/doers/platform/deployer/private/known_hosts
ssh-keygen -lf /srv/doers/platform/deployer/private/known_hosts
```

Compare a impressão com a publicada pelo GitHub em "GitHub's SSH key
fingerprints". Para ed25519 é `SHA256:+DiY3wvvV6TuJJhbpZisF/zLDA0zPMSvHdkr4UvCOqU`.

```bash
sudo git init --bare /srv/doers/platform/deployer/mirror.git
sudo git -C /srv/doers/platform/deployer/mirror.git remote add origin git@github.com:iagocfernandes/doers-platform.git
sudo git -C /srv/doers/platform/deployer/mirror.git config core.sshCommand \
  'ssh -i /srv/doers/platform/deployer/private/git-deploy-key -o BatchMode=yes -o IdentitiesOnly=yes -o UserKnownHostsFile=/srv/doers/platform/deployer/private/known_hosts -o StrictHostKeyChecking=yes'
sudo git -C /srv/doers/platform/deployer/mirror.git fetch origin main:main
```

**GHCR.**

```bash
sudo docker login ghcr.io      # usuário do GitHub e o token read:packages; não use --password na linha de comando
sudo docker pull ghcr.io/iagocfernandes/doers-platform:COMMIT
```

### 5. Unit do Office da `main`

```bash
id -u steve-staging
sudo install -o root -g root -m 0644 ~/doers-platform/deploy/doers-office.service /etc/systemd/system/doers-office.service
sudo systemctl daemon-reload
```

Não reinicie agora: o deployer reinicia na ordem certa. `doers-control` e
`doers-provider-office` já são iguais aos da `main`.

### 6. Ligar o deployer e publicar

```bash
sudo systemctl enable --now doers-deployer.path doers-deployer.timer
commit=COMMIT
requests=/srv/doers/platform/deployer/requests
request_tmp=$(sg doers-deploy -c "mktemp $requests/.request.XXXXXXXX")
cat ~/release-$commit/release.json > "$request_tmp" && chmod 0640 "$request_tmp" && mv -T -- "$request_tmp" "$requests/$commit.json"
watch -n 5 cat /srv/doers/platform/deployer/status.json
```

O pedido vai pelo grupo `doers-deploy`, sem root. Espere `"state": "published"`
com o `commit` escolhido. `busy_retry` significa que o Office ainda tem
trabalho: espere, não force.

### 7. Conferir a publicação

```bash
readlink /srv/doers/platform/app                       # releases/COMMIT
curl -fsS https://doers.srv1954243.hstgr.cloud/api/health   # control_protocol.compatible: true
for s in doers-control doers-office doers-provider-office steve-gateway doers-gustavo doers-whatsapp-status doers-whatsapp-native-pairing doers-chief-whatsapp-relay doers-fazenda-routines; do systemctl show "$s" -p MainPID -p NRestarts -p ActiveState; done | diff ~/antes-deployer.txt -
```

No diff, só os três serviços reiniciados podem mudar. Steve, Gustavo,
WhatsApp, Chief e Fazenda precisam manter o mesmo `MainPID`.

Teste no painel, com sua conta:
1. entrar;
2. conversar com o Steve;
3. abrir memória, rotinas e processos de um agente;
4. abrir Trabalho;
5. abrir Canais (status do WhatsApp do Steve);
6. abrir Integrações;
7. na Fazenda, ver as rotinas: a criação agora é a da administração.

Anote qualquer saída do app como issue `uso-interno`.

### 8. Monitor

```bash
sudo useradd --system --no-create-home --shell /usr/sbin/nologin doers-monitor
sudo install -d -o root -g root -m 0755 /usr/local/lib/doers-monitor
sudo install -o root -g root -m 0644 ~/doers-platform/deploy/monitor/monitor.py /usr/local/lib/doers-monitor/
sudo install -o root -g root -m 0600 ~/doers-platform/deploy/monitor/configs/doers-vps.json /etc/doers/monitor.json
printf '%s\n' 'https://ntfy.sh/<nome-aleatório>' | sudo tee /etc/doers/monitor-webhook.url >/dev/null && sudo chmod 0600 /etc/doers/monitor-webhook.url
sudo install -o root -g root -m 0644 ~/doers-platform/deploy/monitor/doers-monitor.{service,timer} /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl start doers-monitor.service; journalctl -u doers-monitor.service -o cat -n 30 --no-pager
sudo systemctl enable --now doers-monitor.timer
```

Na primeira execução, espere um alerta aberto: `unit_active:doers-provider-joao.service`,
que está em loop desde 23/11 e é corrigido no marco 8. Os outros checks devem
passar. Se `backup_fresh` alertar, a janela do marco 4 não deixou backup
recente em `/var/lib/doers-backup-status`.

## Como desfazer

**A publicação.** O deployer desfaz sozinho e o estado vira `rolled_back`
quando o health falha depois da troca. Para voltar à versão de antes à mão:

```bash
sudo systemctl disable --now doers-deployer.path doers-deployer.timer
sudo ln -sfn "$(cat ~/antes-app.txt)" /srv/doers/platform/app.tmp && sudo mv -T /srv/doers/platform/app.tmp /srv/doers/platform/app
# restaure a linha image: anotada em ~/antes-image.txt em /srv/doers/platform/compose.yml
sudo docker compose -f /srv/doers/platform/compose.yml up -d --no-deps panel
sudo systemctl restart doers-control doers-office doers-provider-office
```

A unit antiga do Office não cria `/run/doers-office-tools`. Se voltar ao
código antigo, a unit nova continua compatível: ela só cria um diretório a
mais.

**O publicador legado.** Volta com `sudo systemctl enable --now doers-app-publisher.timer`.
Só faça isso se o deployer for removido.

**O monitor.** Saia com `sudo systemctl disable --now doers-monitor.timer`.
