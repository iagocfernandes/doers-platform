# Marco 8b: Steve da Doers em container (desenho e decisões pendentes)

Escrito em 17/12/2026. Desenho, decisões D1–D5 e **rascunho** do procedimento
da janela, com as recomendações. O rascunho só vira procedimento depois que o
titular confirmar D1–D5 e o código do relay (D4) estiver mesclado.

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

## Decisões para o titular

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

## Rascunho do procedimento (com as recomendações de D1–D5)

Já está no repositório: o perfil `deploy/tenants/profiles/doers.json` (uid
22003, sub-rede `172.31.242.0/24`). O `render.py --tenant doers` gera a unit,
o compose, o tmpfiles e o firewall, e a suíte de tenants passa com ele.

Falta antes da janela:
- o código do relay para conferir o gateway dentro do container (D4);
- `deploy/deployer/configs/doers-vps.json` na forma pós-migração;
- um script de cópia do home que confira dono e modo de cada arquivo.

**Pré-requisitos:**
- janelas 4, 5 e 8a feitas;
- um backup verificado do dia, com `steve-home` e `steve-linux-home`;
- Office drenado e o time avisado de 30 a 60 minutos sem Steve.

1. **Foto do antes.** Rode `docker network ls` e `ip route` e confirme que
   `172.31.242.0/24` está livre. Rode `getent passwd 22003` e confirme que
   está vazio. Guarde a lista de rotinas do Steve pelo painel.
2. **Gerar e instalar o tenant**, conforme `deploy/tenants/README.md`, seção
   "Instalação autorizada no host", **sem** `bootstrap.py`: o home vem do
   Steve. Construa a imagem com `TENANT_UID=22003`, `TENANT_GID=987` e
   `TENANT_USER=doers-doers`.
3. **Parar o Steve no host**: `steve-gateway`, `doers-whatsapp-status`,
   `doers-whatsapp-native-pairing` e `doers-chief-whatsapp-relay`. Confirme
   `inactive` e que a porta 3000 fechou.
4. **Copiar o home**, sem mover:
   ```bash
   sudo rsync -aHAX --numeric-ids /srv/doers/steve/ /srv/doers/tenants/doers/home/
   sudo chown -R 22003:987 /srv/doers/tenants/doers/home
   sudo find /srv/doers/tenants/doers/home ! -uid 22003 | head
   ```
   O `find` deve sair vazio. Faça o mesmo com `steve-linux-home` para
   `linux-home`.
5. **WhatsApp (D2):** sessão migrada pelo roteiro de
   `deploy/tenants/NATIVE-WHATSAPP-MIGRATION.md`, adaptado ao slug `doers`.
6. **Subir o tenant**: `systemctl enable --now doers-doers.service`.
   Depois, `smoke.py --tenant doers` e `isolation_smoke.py`.
7. **Painel:**
   - troque no `agent-bindings.json` os sockets do Steve pelos de `/run/doers-doers/…`;
   - acrescente `/run/doers-doers:/run/doers-doers:ro` ao compose do painel;
   - recrie o painel com `docker compose up -d --no-deps panel`.
8. **Host:** `disable --now` em `doers-control`, `doers-office` e
   `doers-provider-office`. Instale a configuração nova do deployer e
   `systemctl disable --now doers-loopback-guard` (marco 6).
9. **Conferir:**
   - uma conversa pelo painel e pelo WhatsApp;
   - memória, rotinas, processos, Trabalho, Canais e Integrações;
   - as integrações no seu privado (D4);
   - as rotinas iguais às da foto do passo 1.
10. **Como desfazer:**
    - parar `doers-doers`;
    - voltar o `agent-bindings.json` e o compose;
    - religar os serviços do host do passo 3 e do passo 8.

    O home antigo continua intacto em `/srv/doers/steve`.

## Próximo passo

Com D1–D5 confirmadas, o agente faz o código do relay (D4) e a configuração
pós-migração do deployer, com testes, e transforma este rascunho no
procedimento final.
