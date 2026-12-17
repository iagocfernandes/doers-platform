# Janela do marco 6: `needrestart` só lista e a porta 3000 do Steve fica fechada para outros usuários

Procedimento revisado para o titular aprovar e executar. Escrito em
17/12/2026. Nada aqui foi executado no servidor.

Esta janela é curta, não reinicia nenhum serviço da plataforma e pode ser feita
a qualquer momento, antes ou depois dos marcos 4 e 5.

## O que foi visto (só leitura, 17/12)

- **`unattended-upgrades` está ligado.** `/etc/needrestart/needrestart.conf`
  usa o padrão, sem nada em `conf.d/`. Fora de terminal, o padrão do
  needrestart reinicia sozinho os serviços afetados por uma atualização. Um
  update de `libssl` ou `python3` pode reiniciar o Steve, o Office ou o
  pareamento do WhatsApp sem aviso, no meio de uma conversa ou de um
  trabalho.
- **A bridge do WhatsApp do Steve escuta em `127.0.0.1:3000` sem
  autenticação.** Qualquer usuário do host pode mandar mensagem como o Steve,
  por exemplo `doers-joao`, `doers-ops`, `doers-chief-wa-relay` ou o futuro
  `doers-monitor`. A bridge é código do Hermes, fixado por hash em
  `backend/whatsapp_native_policy.py`.

## Decisão de implementação (o titular pode vetar antes da janela)

O plano dizia que a porta 3000 passaria a exigir token. Isso exigiria mudar o
`bridge.js` do Hermes e o adaptador do gateway, trocar o hash fixado e
republicar o Steve. O resultado é o mesmo com uma regra do kernel: só o root e
o uid 999 (`steve-staging`) conectam na porta 3000 do loopback. A regra fica
numa tabela própria do nftables, sem tocar nas regras do Docker, e é testada no
CI (`deploy/hardening/smoke-loopback-guard.sh`).

Quem precisa da porta e roda como:
- `steve-gateway`: `steve-staging` (999);
- `doers-whatsapp-status`: 999;
- `doers-whatsapp-native-pairing`: 999;
- `doers-whatsapp-native-activation`: root.

O Chief não usa a porta. Ele fala por socket Unix.

No marco 8, o Steve vai para um container com rede própria, e a porta 3000
deixa de existir no host. Nesse marco a regra sai.

## Na janela

Comandos no `doers-vps`, com `sudo`, a partir do checkout da `main` em
`~/doers-platform`.

### 1. Foto do antes

```bash
for s in steve-gateway doers-whatsapp-status doers-whatsapp-native-pairing; do systemctl show "$s" -p MainPID -p NRestarts -p ActiveState; done | tee ~/antes-marco6.txt
sudo needrestart -b -r l | head -40
sudo ss -ltnp 'sport = :3000'
```

O `ss` mostra o processo dono da porta. Confirme que é o `node` do
`steve-gateway`, com usuário `steve-staging`.

### 2. `needrestart` só lista

```bash
sudo install -o root -g root -m 0644 ~/doers-platform/deploy/hardening/needrestart-doers.conf /etc/needrestart/conf.d/50-doers.conf
sudo needrestart -b | grep -i 'NEEDRESTART-' | head
```

A partir daqui, os serviços que precisam de restart aparecem na lista, e o
restart fica para uma janela. O próprio kernel continua pedindo reboot do
jeito de sempre (`/var/run/reboot-required`).

### 3. Regra da porta 3000

```bash
sudo install -d -o root -g root -m 0755 /etc/doers
sudo install -o root -g root -m 0644 ~/doers-platform/deploy/hardening/doers-loopback-guard.nft /etc/doers/doers-loopback-guard.nft
sudo nft -c -f /etc/doers/doers-loopback-guard.nft
sudo install -o root -g root -m 0644 ~/doers-platform/deploy/hardening/doers-loopback-guard.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now doers-loopback-guard.service
sudo nft list table inet doers_loopback_guard
```

### 4. Conferir

```bash
# Um usuário qualquer não conecta:
sudo -u nobody python3 -c "import socket; socket.create_connection(('127.0.0.1', 3000), timeout=2)" && echo FALHOU || echo bloqueado
# O Steve continua conectado:
sudo -u steve-staging python3 -c "import socket; socket.create_connection(('127.0.0.1', 3000), timeout=2).close(); print('ok')"
for s in steve-gateway doers-whatsapp-status doers-whatsapp-native-pairing; do systemctl show "$s" -p MainPID -p NRestarts -p ActiveState; done | diff ~/antes-marco6.txt -
```

O `diff` deve sair vazio. Depois, faça o teste de verdade:
1. mande uma mensagem ao Steve pelo WhatsApp e veja a resposta;
2. abra Canais no painel e confira o status do WhatsApp do Steve.

Por alguns minutos, acompanhe o contador da regra:
`sudo nft list chain inet doers_loopback_guard output`. Se ele subir sem
ninguém testar, algum processo legítimo roda com outro usuário: anote o
usuário com `sudo journalctl -k` ou `ss -tnp` e remova a regra (abaixo) até
corrigir no repositório.

## Como desfazer

```bash
sudo systemctl disable --now doers-loopback-guard.service      # apaga a tabela
sudo rm /etc/needrestart/conf.d/50-doers.conf                  # volta ao padrão do needrestart
```

Nenhum dos dois passos reinicia serviços.
